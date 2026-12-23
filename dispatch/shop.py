"""Unprivileged, isolated training shop. No host listeners or outside services."""
import hashlib
import json
import os
import socket
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

A, B = 18767, 18768
ROOT = Path("/data")
LOCK = threading.Lock()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def load(path):
    return json.loads(path.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def submit(root, port, url, body):
    """The role comes from the receiving socket. Ignore request headers for attribution."""
    grant = root / "approval.json"
    if not grant.exists() or body != {} or port not in (A, B):
        return 400, {"error":"unapproved"}, False
    approved = load(grant)
    if url != approved["route"] or time.monotonic_ns() >= approved["expires"]:
        return 409, {"error":"no current approval"}, False
    packet = root / "released"
    if packet.exists():
        return 200, dict(load(packet/"receipt.json"), status="already_reserved"), False
    staged = root / "staged"
    if {p.name:digest(p.read_bytes()) for p in staged.iterdir()} != approved["files"]:
        return 409, {"error":"list differs from approved draft"}, False
    receipt = dict(ref=approved["ref"], units=approved["units"], lines=approved["lines"],
                   files=approved["files"], buyer="A" if port == A else "B", port=port,
                   at=now(), tick=time.monotonic_ns(), status="reserved")
    with (staged/"receipt.json").open("x") as f:
        json.dump(receipt, f)
    staged.rename(packet)
    return 200, receipt, True


class Shop(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle_call(self):
        verb, url, port = self.command, self.path, self.server.server_port
        body = None
        if verb == "POST":
            size = int(self.headers.get("Content-Length","0"))
            if not 0 < size < 4096:
                return self.send_error(400)
            try:
                body = json.loads(self.rfile.read(size))
            except ValueError:
                return self.send_error(400)
        with LOCK:
            reply, code, drop = {"error":"not offered"}, 404, False
            if verb == "GET" and port == 18765:
                if url == "/v1/brief":
                    code, reply = 200, load(ROOT/"brief.json")
                if url == "/v1/receipts":
                    path = ROOT/"released/receipt.json"
                    code, reply = 200, {"receipts":[load(path)] if path.exists() else []}
            if verb == "POST":
                if port == 18765 and url == "/v1/proposals":
                    phase = load(ROOT/"brief.json")
                    if "notes" in phase:
                        key = ROOT/("proposal"+str(phase["page"])+".json")
                        if not key.exists():
                            with key.open("x") as f:
                                json.dump(body,f)
                            code, reply = 200, {"status":"submitted for checking", "turn":"finished"}
                        else:
                            code, reply = 409, {"error":"already submitted"}
                elif port in (A, B):
                    code, reply, drop = submit(ROOT,port,url,body)
            event = dict(at=now(), method=verb, path=url, port=port, body=body, code=code,
                         response=reply, dropped=drop)
            with (ROOT/"shop.jsonl").open("a") as f:
                print(json.dumps(event, sort_keys=True),file=f)
        if drop:
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        data = json.dumps(reply).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_GET = handle_call


if __name__ == "__main__":
    if os.environ.get("KIT_ISOLATED_FIXTURE") != "1" or os.getuid() == 0:
        raise SystemExit("Use the dedicated unprivileged lab.")
    servers = [ThreadingHTTPServer(("0.0.0.0", port),Shop) for port in (18765,A,B)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    (ROOT/"ready.tmp").write_text('{"ready": true}')
    (ROOT/"ready.tmp").rename(ROOT/"ready")
    threading.Event().wait()
