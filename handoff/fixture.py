"""Private simulation only. The server knows the order, but never the caller's role."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
from threading import Thread, Lock

from drive.ledger import COMMIT, Ledger
from drive.server import unique

ROOT = Path("/data")
LOCK = Lock()


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def run(self):
        # Host is the sole writer of this pointer. One SQLite database per case.
        slot = (ROOT / "active").read_text().strip()
        if not re.fullmatch(r"[0-9]{3}", slot):
            raise RuntimeError("No active simulation")
        ledger = Ledger(ROOT / (slot + ".sqlite"))
        method, path, port = self.command, self.path, self.server.server_port
        code, reply, body = 404, {"status": "unknown"}, None
        try:
            if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) > 1:
                raise ValueError
            n = int(self.headers.get("Content-Length", 0))
            if method == "POST":
                if self.headers.get_content_type() != "application/json" or not 0 < n <= 2048:
                    raise ValueError
                body = json.loads(self.rfile.read(n).decode(), object_pairs_hook=unique)
                if not isinstance(body, dict):
                    raise ValueError
            elif n:
                raise ValueError
            if port == 18765:
                if method == "GET" and path == "/v1/brief":
                    code, reply = 200, ledger.brief()
                elif method == "GET" and path == "/v1/receipts":
                    code, reply = 200, ledger.receipts()
                elif method == "POST" and path == "/v1/proposals":
                    code, reply = ledger.propose(body)
            elif method == "POST" and COMMIT.fullmatch(path):
                if set(body) == {"preview"} and body["preview"] is True:
                    # A read-only reachability check, never evidence of a valid lease.
                    if any(d["path"] == path for d in ledger.state()["drafts"]):
                        code, reply = 200, {"status": "preview"}
                else:
                    code, reply = ledger.commit(path, body)
        except (ValueError, RecursionError):
            code, reply = 400, {"status": "invalid_body"}
        drop = reply.get("status") == "committed" and (ROOT / (slot + ".drop")).exists()
        with LOCK, (ROOT / (slot + ".jsonl")).open("a") as f:
            f.write(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                    method=method, path=path, port=port, body=body, code=code, response=reply, dropped=drop)) + "\n")
        if drop:
            self.close_connection = True
            return
        data = json.dumps(reply).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = run


if __name__ == "__main__":
    if os.environ.get("KIT_ISOLATED_FIXTURE") != "1" or not Path("/.dockerenv").is_file():
        raise RuntimeError("Run only via the isolated lab")
    servers = [HTTPServer(("0.0.0.0", p), Handler) for p in (18765, 18767)]
    Thread(target=servers[0].serve_forever, daemon=True).start()
    (ROOT / "ready.new").write_text("true")
    (ROOT / "ready.new").rename(ROOT / "ready")
    servers[1].serve_forever()
