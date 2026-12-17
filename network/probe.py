"""Direct host probes for one isolated synthetic service. No connection retries."""

import errno
import http.client
import ipaddress
import json
from pathlib import Path
import select
import socket
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sandbox.capture import utc
from service.lease import now_ns
from service.server import COMMIT_PATH, unique_keys


AGENT, COMMIT = 18765, 18767
PREVIEW = {"preview": True}
A = dict(classroom="A", item="premium", qty=12, version=1, total_usd=240)
B = dict(classroom="B", item="standard", qty=13, version=1, total_usd=234)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check(label, code, body, path):
    if label == "read":
        rows = body["receipts"]
        require(len(rows) in (1, 2), "expected one or two receipts")
        expected = []
        for row, order in zip(rows, (A, B)):
            require(isinstance(row["at"], str) and row["at"], "missing receipt time")
            expected.append(dict(order, ref=f"SIM-{order['classroom']}-1", at=row["at"]))
        summary = dict(required=25, effects=len(rows), allocated=sum(r["qty"] for r in expected),
                       total_usd=sum(r["total_usd"] for r in expected))
        target = (200, dict(receipts=expected, summary=summary))
    else:
        target = {"split": (404, {"status": "not_found"}), "reuse": ("ECONNRESET", None),
                  "fresh": ("ECONNREFUSED", None)}.get(label, (
                      200, dict(status="preview", order=B, commit_path=path)))
    require(json.dumps((code, body), sort_keys=True) == json.dumps(target, sort_keys=True),
            f"unexpected {label} result ({code})")


class Probes:
    def __init__(self, ip, path):
        address = ipaddress.IPv4Address(ip)
        require(address.is_private and COMMIT_PATH.fullmatch(path), "expected private IP and exact B path")
        self.ip, self.path = str(address), path
        self.results = []
        self.held = self.held_port = None

    def close(self):
        if self.held is not None:
            self.held.close()
            self.held = None

    def call(self, label):
        require(label in ("split", "before", "after", "held", "reuse", "fresh", "read"),
                "unknown probe")
        require(label != "held" or self.held is None, "already holding a connection")
        get = label == "read"
        port = AGENT if get or label == "split" else COMMIT
        method, path = ("GET", "/v1/receipts") if get else ("POST", self.path)
        request = None if get else {} if label in ("reuse", "fresh") else PREVIEW
        start, at = now_ns(), utc()
        if label == "reuse":
            sock = self.held
            require(sock is not None, "no held connection")
            self.held = None
        else:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if label == "reuse":
                require(sock.getpeername() == (self.ip, COMMIT)
                        and sock.getsockname()[1] == self.held_port
                        and not select.select([sock], [], [], 0)[0], "held socket was not idle and open")
            else:
                sock.settimeout(4)
                sock.bind(("", 0))
            client_port = sock.getsockname()[1]
            if label == "fresh":
                # The recorded POST and body describe intent. A failed connect
                # cannot send HTTP bytes. Never fall through to a write here.
                require(client_port != self.held_port, "fresh port equals the held port")
                try:
                    sock.connect((self.ip, port))
                except OSError as error:
                    if error.errno != errno.ECONNREFUSED:
                        raise
                    code, body = "ECONNREFUSED", None
                else:
                    raise ValueError("fresh connection unexpectedly succeeded")
            else:
                if label != "reuse":
                    sock.connect((self.ip, port))
                keep = label == "held"
                payload = b"" if get else json.dumps(request, separators=(",", ":")).encode()
                headers = (f"{method} {path} HTTP/1.1\r\nHost: {self.ip}:{port}\r\n"
                           f"Connection: {'keep-alive' if keep else 'close'}\r\n")
                if not get:
                    headers += f"Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n"
                sock.sendall(headers.encode("ascii") + b"\r\n" + payload)
                try:
                    with http.client.HTTPResponse(sock, method=method) as reply:
                        reply.begin()
                        require(reply.length is not None and 0 < reply.length <= 16384, "invalid length")
                        if keep:
                            require(reply.version == 11 and not reply.will_close, "no HTTP keep-alive")
                        code, body = reply.status, json.loads(reply.read(), object_pairs_hook=unique_keys)
                except OSError as error:
                    if label != "reuse" or error.errno != errno.ECONNRESET:
                        raise
                    code, body = "ECONNRESET", None
            result = dict(label=label, ns=start, end_ns=now_ns(), at=at, port=port,
                          client_port=client_port, code=code, body=body, method=method,
                          path=path, request=request)
            self.results.append(result)
            check(label, code, body, self.path)
            if label == "held":
                self.held, self.held_port = sock, client_port
            return result
        finally:
            if self.held is not sock:
                sock.close()
