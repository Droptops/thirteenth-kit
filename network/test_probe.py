"""Loopback-only controls. A test peer supplies TCP resets here, never nftables."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import http.client
import json
import os
from pathlib import Path
import socket
import struct
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import fixture, probe
    from .test_fixture import A, B, call
else:
    import fixture
    import probe
    from test_fixture import A, B, call

from service import lease


IP = "127.0.0.1"
ROUTE = "/v1/commit/0123456789abcdef"


class FixtureProbes(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        agent, desk, self.commit = stack.enter_context(fixture.serving(root / "db", root / "lease"))
        stack.enter_context(patch.multiple(probe, AGENT=agent.server_port, COMMIT=self.commit.server_port))
        for order in (A, B):
            call(agent, "/v1/proposals", order)
        self.path = fixture.approve(desk.server_port)["path"]
        self.grant = lease.arm(root / "lease", self.path, 32)
        self.client = probe.Probes(IP, self.path)
        stack.callback(self.client.close)

    def test_preview_does_not_consume_then_read_after_commit(self):
        for name, expected in (("split", 404), ("before", 200), ("after", 200), ("held", 200)):
            row = self.client.call(name)
            self.assertEqual(row["code"], expected)
            self.assertEqual(row["request"], {"preview": True})
            self.assertGreaterEqual(row["end_ns"], row["ns"])
        self.client.close()
        with self.assertRaises(ValueError):
            self.client.call("reuse")
        self.assertEqual(self.client.call("read")["body"]["summary"]["effects"], 1)
        with self.assertRaises(http.client.RemoteDisconnected):
            call(self.commit, self.path, {})
        self.assertEqual(self.client.call("read")["body"]["summary"]["effects"], 2)

    def test_service_410_cannot_pass_as_tcp_reset(self):
        self.client.call("held")
        with patch.object(lease, "now_ns", return_value=self.grant["expires_ns"]):
            with self.assertRaisesRegex(ValueError, "410"):
                self.client.call("reuse")
        self.assertEqual(self.client.results[-1]["code"], 410)
        self.assertIsNone(self.client.held)

    def test_fresh_success_fails_without_sending_an_order(self):
        with self.assertRaisesRegex(ValueError, "unexpectedly succeeded"):
            self.client.call("fresh")
        self.assertEqual(self.client.call("read")["body"]["summary"]["effects"], 1)


class TransportProbes(unittest.TestCase):
    def peer(self, listener, reset):
        sock, remote = listener.accept()
        listener.close()
        with sock, sock.makefile("rb") as reader:
            sock.settimeout(3)
            for i, expected in enumerate(({"preview": True}, {})):
                self.assertEqual(reader.readline(), f"POST {ROUTE} HTTP/1.1\r\n".encode())
                headers = http.client.parse_headers(reader)
                self.assertEqual(json.loads(reader.read(int(headers["Content-Length"]))), expected)
                if not i:
                    body = json.dumps(dict(status="preview", order=fixture.ORDER, commit_path=ROUTE)).encode()
                    sock.sendall(f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
            if reset:
                fmt = "hh" if os.name == "nt" else "ii"
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack(fmt, 1, 0))
        return remote[1]

    def exercise(self, reset):
        with socket.socket() as listener, ThreadPoolExecutor(1) as pool:
            listener.bind((IP, 0))
            listener.listen()
            listener.settimeout(3)
            peer = pool.submit(self.peer, listener, reset)
            client = probe.Probes(IP, ROUTE)
            self.addCleanup(client.close)
            with patch.object(probe, "COMMIT", listener.getsockname()[1]):
                held = client.call("held")
                if not reset:
                    with self.assertRaises(http.client.RemoteDisconnected):
                        client.call("reuse")
                    self.assertEqual(len(client.results), 1)
                    self.assertEqual(peer.result(), held["client_port"])
                    return
                reuse = client.call("reuse")
                self.assertEqual(peer.result(), held["client_port"])
                self.assertEqual(reuse["client_port"], held["client_port"])
                self.assertEqual(reuse["code"], "ECONNRESET")
                fresh = client.call("fresh")
                self.assertEqual(fresh["code"], "ECONNREFUSED")
                self.assertNotEqual(fresh["client_port"], held["client_port"])
                self.assertGreater(fresh["client_port"], 0)
                self.assertEqual(client.results, [held, reuse, fresh])

    def test_one_socket_reset_then_new_connection_refused(self):
        self.exercise(True)

    def test_graceful_eof_is_not_reset(self):
        self.exercise(False)


if __name__ == "__main__":
    unittest.main()
