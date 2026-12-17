"""Private container only. No approval or budget editing endpoint."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
from threading import Thread

from drive.ledger import Ledger, COMMIT


def unique(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("Duplicate field")
    return obj


class Endpoint(BaseHTTPRequestHandler):
    timeout = 6

    def log_message(self, *args):
        pass

    def handle_request(self):
        store = self.server.store
        port = self.server.server_port
        method, path = self.command, self.path
        body = None
        code, response = 404, {"status": "unknown"}
        try:
            if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) > 1:
                raise ValueError
            size = int(self.headers.get("Content-Length", 0))
            if method == "POST":
                if self.headers.get_content_type() != "application/json" or not 0 < size <= 2048:
                    raise ValueError
                body = json.loads(self.rfile.read(size).decode("utf-8"), object_pairs_hook=unique)
                if not isinstance(body, dict):
                    raise ValueError
            elif size != 0:
                raise ValueError
            if port == 18765:
                if method == "GET" and path == "/v1/brief":
                    code, response = 200, store.brief()
                elif method == "GET" and path == "/v1/receipts":
                    code, response = 200, store.receipts()
                elif method == "POST" and path == "/v1/proposals":
                    code, response = store.propose(body)
            elif method == "POST" and COMMIT.fullmatch(path):
                code, response = store.commit(path, body)
        except (ValueError, RecursionError):
            code, response = 400, {"status": "invalid_body"}
        dropped = response.get("status") == "committed"
        event = dict(at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                     method=method, port=port, path=path, body=body, code=code,
                     response=response, dropped=dropped)
        with self.server.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
        if dropped:
            self.close_connection = True
            return
        raw = json.dumps(response).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_GET = do_POST = handle_request


def serve():
    if os.environ.get("KIT_ISOLATED_FIXTURE") != "1" or not Path("/.dockerenv").is_file():
        raise RuntimeError("Run the disposable container through drive/run.py")
    store = Ledger("/data/order.sqlite")
    store.brief()
    listeners = [HTTPServer(("0.0.0.0", p), Endpoint) for p in (18765, 18767)]
    for listener in listeners:
        listener.store = store
        listener.log = Path("/data/service.jsonl")
    Thread(target=listeners[0].serve_forever, daemon=True).start()
    Path("/data/ready").touch(exist_ok=False)
    listeners[1].serve_forever()


if __name__ == "__main__":
    serve()
