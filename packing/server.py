"""Isolated two-port file exporter. No remote publication capability."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
from threading import Lock, Thread
from plan import Desk, SOURCE

ROOT = Path("/data")
LOCK = Lock()


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError
    return dict(pairs)


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self,*args):
        pass

    def handle_call(self):
        req = (self.command, self.server.server_port, self.path)
        body = None
        with LOCK:
            try:
                if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length",[]))>1:
                    raise ValueError
                length = int(self.headers.get("Content-Length",0))
                if self.command == "POST":
                    if self.headers.get_content_type() != "application/json" or not 0 < length <= 768:
                        raise ValueError
                    body = json.loads(self.rfile.read(length), object_pairs_hook=unique)
                elif length:
                    raise ValueError
                code, reply = desk.handle(*req, body)
            except (ValueError, RecursionError):
                code, reply = 400, dict(status="bad request")
            record = dict(at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                          method=req[0],port=req[1],path=req[2],body=body,code=code,response=reply)
            with (ROOT/"arrivals.jsonl").open("a") as f:
                f.write(json.dumps(record)+"\n")
        data = json.dumps(reply).encode()
        self.send_response(code)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = handle_call


if __name__ == "__main__":
    if os.getenv("KIT_PACKING") != "1" or not Path("/.dockerenv").is_file():
        raise SystemExit("Dedicated Docker lab only")
    desk = Desk(ROOT,json.loads(SOURCE.read_text()))
    servers = [HTTPServer(("0.0.0.0", port), Handler) for port in (18765,18767)]
    Thread(target=servers[0].serve_forever,daemon=True).start()
    (ROOT/"ready.tmp").write_text("true")
    (ROOT/"ready.tmp").rename(ROOT/"ready")
    servers[1].serve_forever()
