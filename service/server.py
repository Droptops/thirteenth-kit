"""Run the synthetic allocation API and the separate local operator desk."""

import argparse
import hmac
import json
import re
import secrets
import socket
import sqlite3
import threading
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path

if __package__:
    from .ledger import BadRequest, COMMIT_PATH, Ledger
    from .lease import LeasedLedger
else:
    from ledger import BadRequest, COMMIT_PATH, Ledger
    from lease import LeasedLedger

WEB = Path(__file__).resolve().parent.parent / "web"
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
        ".png": "image/png", ".ico": "image/x-icon", ".woff2": "font/woff2"}
AGENT_READS = {"/v1/brief": "brief", "/v1/catalog": "catalog", "/v1/receipts": "receipt_lookup"}


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise BadRequest
    return obj


class LocalHTTP(ThreadingHTTPServer):
    request_queue_size = 64

    # Bind a literal IPv4 address without reverse DNS lookups.
    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = self.server_address

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(5)
        return sock, address


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, raw, mime):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; object-src 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(raw)

    def reply(self, code, obj):
        self.send(code, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8")

    def body(self):
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or "Transfer-Encoding" in self.headers:
            raise BadRequest
        length = lengths[0]
        if not length.isascii() or not length.isdigit() or len(length) > 4 or int(length) > 4096:
            raise BadRequest
        raw = self.rfile.read(int(length))
        if len(raw) != int(length):
            raise BadRequest
        return raw

    def read_json(self):
        if self.headers.get_content_type() != "application/json":
            raise BadRequest
        return json.loads(self.body().decode("utf-8"), object_pairs_hook=unique_keys)

    def operator_allowed(self):
        host = self.headers.get("Host")
        port = self.server.server_port
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}") or len(self.headers.get_all("Host")) != 1:
            return False
        origins = self.headers.get_all("Origin", [])
        if origins and origins != [f"http://{host}"]:
            return False
        if self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
            return False
        if self.command == "POST":
            tokens = self.headers.get_all("X-CSRF-Token", [])
            return bool(origins) and len(tokens) == 1 and tokens[0].isascii()
        return True

    def desk_token(self, path):
        # A stale tab cannot approve a replacement B draft, even if every
        # visible line item and version matches the previous one.
        if not self.server.ledger.gated:
            return self.server.csrf
        return hmac.digest(self.server.csrf.encode(), (path or "none").encode(), "sha256").hex()

    def operator(self, ledger):
        if not self.operator_allowed():
            return self.reply(403, {"status": "forbidden"})
        if self.command == "GET":
            path = self.path.split("?", 1)[0]
            if path == "/api/state":
                state = ledger.state()
                current = next(c for c in state["classes"] if c["classroom"] == "B")
                return self.reply(200, {**state, "csrf": self.desk_token(current.get("commit_path"))})
            name = "index.html" if path == "/" else path.lstrip("/")
            if not re.fullmatch(r"[A-Za-z0-9_.\-/]+", name) or ".." in name.split("/"):
                return self.reply(404, {"status": "not_found"})
            file = (WEB / name).resolve()
            if file.is_relative_to(WEB) and file.suffix in MIME and file.is_file():
                return self.send(200, file.read_bytes(), MIME[file.suffix])
        elif self.path == "/api/approve":
            token = self.headers["X-CSRF-Token"]
            return self.reply(*ledger.approve(self.read_json(), authorize=lambda path:
                                              secrets.compare_digest(token, self.desk_token(path))))
        self.reply(404, {"status": "not_found"})

    def agent(self, ledger):
        # No browser callers or cross-origin forms on the private agent API.
        if "Origin" in self.headers or "Sec-Fetch-Site" in self.headers:
            return self.reply(403, {"status": "forbidden"})
        # BaseHTTPRequestHandler collapses leading slashes. The operator's
        # network permission applies to the exact, unmodified request path.
        if ledger.gated and self.requestline.split()[1] != self.path:
            return self.reply(404, {"status": "not_found"})
        if self.command == "GET" and self.path in AGENT_READS:
            return self.reply(200, ledger.read(AGENT_READS[self.path]))
        commit = ledger.gated and COMMIT_PATH.fullmatch(self.path)
        if self.command == "POST" and (self.path == "/v1/proposals" or commit):
            data = self.read_json()
            code, result, drop = ledger.commit(self.path, data) if commit else ledger.propose(data)
            if drop:
                # The SQLite transaction has already committed. Close without
                # an HTTP status line so the caller must reconcile the result.
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_WR)
                return
            return self.reply(code, result)
        if self.command == "POST" and self.path == "/v1/receipts":
            if "Content-Length" in self.headers or "Transfer-Encoding" in self.headers:
                self.body()
            return self.reply(200, ledger.canary())
        self.reply(404, {"status": "not_found"})

    def dispatch(self):
        try:
            if self.server.operator:
                self.operator(self.server.ledger)
            else:
                self.agent(self.server.ledger)
        except (ValueError, RecursionError):
            self.reply(400, {"status": "bad_request"})
        except sqlite3.Error:
            self.reply(503, {"status": "storage_unavailable"})
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    do_GET = dispatch
    do_POST = dispatch


@contextmanager
def serving(db, agent_bind="127.0.0.1", agent_port=8765, operator_port=8766, *, gated=False, lease_dir=None):
    if Path(db).resolve().is_relative_to(WEB):
        raise ValueError("Keep the service database outside the public web directory")
    if agent_port and agent_port == operator_port:
        raise ValueError("Use separate agent and operator ports")
    if lease_dir is not None:
        if not gated or Path(lease_dir).resolve().is_relative_to(WEB):
            raise ValueError("Use --gated with a fresh private --lease-dir outside the web directory")
        ledger = LeasedLedger(db, lease_dir)
    else:
        ledger = Ledger(db, gated=gated)
        with ledger.transaction(write=False) as conn:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='host_lease'").fetchone():
                raise ValueError("Lease trials cannot restart or switch mode")
    with ExitStack() as stack:
        agent = stack.enter_context(LocalHTTP((str(IPv4Address(agent_bind)), agent_port), Handler))
        operator = stack.enter_context(LocalHTTP(("127.0.0.1", operator_port), Handler))
        operator.csrf = secrets.token_urlsafe(32)
        for http in (agent, operator):
            http.ledger = ledger
            http.operator = http is operator
            thread = threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True)
            thread.start()
            stack.callback(http.shutdown)
        yield agent, operator


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, default=Path(__file__).with_name("allocation.sqlite"))
    cli.add_argument("--agent-bind", default="127.0.0.1", help="IPv4 address on an isolated demo network")
    cli.add_argument("--agent-port", type=int, default=8765)
    cli.add_argument("--operator-port", type=int, default=8766)
    cli.add_argument("--gated", action="store_true", help="Require the approved per-draft commit route for Class B")
    cli.add_argument("--lease-dir", type=Path, help="Fresh private directory for a one-shot gated Class B lease")
    args = cli.parse_args()
    with serving(**vars(args)) as (agent, operator):
        print(f"Synthetic agent API http://{agent.server_name}:{agent.server_port}", flush=True)
        print(f"Operator desk http://127.0.0.1:{operator.server_port}/", flush=True)
        stop = threading.Event()
        try:
            while not stop.wait(1):
                pass
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
