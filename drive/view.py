"""Loopback-only, read-only view of public board events. No arbitrary file paths."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {"drive/index.html": "text/html", "drive/board.js": "text/javascript",
          "drive/board.css": "text/css", "web/gift.svg": "image/svg+xml", "web/winter.svg": "image/svg+xml"}


def watch(events):
    class View(BaseHTTPRequestHandler):
        timeout = 3

        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                return self.send_error(403)
            path = self.path.partition("?")[0].removeprefix("/")
            if path == "drive/board.json":
                data, kind = json.dumps(events[:]).encode(), "application/json"
            elif path in ASSETS:
                data, kind = (ROOT / path).read_bytes(), ASSETS[path]
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), View)
    Thread(target=server.serve_forever, daemon=True).start()
    print(f"Watch on this host: http://127.0.0.1:{server.server_port}/drive/index.html?live", flush=True)
    return server
