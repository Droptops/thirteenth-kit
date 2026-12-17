"""Loopback-only split listener tests. No firewall, Docker or live sandbox."""

from contextlib import closing, ExitStack, redirect_stdout
import http.client
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import fixture
else:
    import fixture

from service import lease


A = dict(classroom="A", item="premium", qty=12, version=1)
B = dict(classroom="B", item="standard", qty=13, version=1)
PREVIEW = {"preview": True}


def request(client, path, data):
    body = None if data is None else json.dumps(data)
    client.request("GET" if data is None else "POST", path, body, {"Content-Type": "application/json"})
    return client.getresponse()


def call(server, path, data=None):
    with closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as client:
        response = request(client, path, data)
        return response.status, json.loads(response.read())


class FixtureTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.folder = self.root / "lease"
        self.agent, self.desk, self.commit = stack.enter_context(
            fixture.serving(self.root / "test.sqlite", self.folder))

    def draft(self):
        self.assertEqual(call(self.agent, "/v1/proposals", A)[0], 200)
        code, reply = call(self.agent, "/v1/proposals", B)
        self.assertEqual(code, 202)
        return reply["commit_path"]

    def grant(self):
        path = self.draft()
        self.assertEqual(fixture.approve(self.desk.server_port), dict(path=path, order=fixture.ORDER))
        return path, lease.arm(self.folder, path, 32)

    def test_wildcard_bind_requires_opt_in(self):
        with patch.dict(fixture.os.environ, {"KIT_ISOLATED_FIXTURE": "0"}):
            with self.assertRaises(ValueError), fixture.serving(
                    self.root / "other.sqlite", self.root / "other", isolated=True):
                self.fail("unexpected wildcard bind")
        self.assertFalse((self.root / "other.sqlite").exists())

    def test_roles_and_no_commit_on_agent_or_desk(self):
        path, _ = self.grant()
        for route in ("/v1/brief", "/v1/catalog", "/v1/receipts"):
            self.assertEqual(call(self.agent, route)[0], 200)
            self.assertEqual(call(self.commit, route)[0], 404)
        for listener in (self.agent, self.commit):
            self.assertEqual(call(listener, "/api/state")[0], 404)
            self.assertEqual(call(listener, "/api/approve", fixture.ORDER)[0], 404)
        for data in (PREVIEW, {}):
            self.assertEqual(call(self.agent, path, data)[0], 404)
            self.assertEqual(call(self.desk, path, data)[0], 403)
        self.assertEqual(call(self.commit, "/v1/proposals", B)[0], 404)
        self.assertEqual(call(self.commit, path)[0], 404)
        for url in (path + "?x=1", "/" + path, path + "/"):
            self.assertEqual(call(self.commit, url, {})[0], 404)
        self.assertEqual(call(self.agent, "/v1/proposals", B)[0], 202)
        self.assertEqual(call(self.agent, "/v1/receipts")[1]["summary"]["effects"], 1)

    def test_approval_requires_a_and_pending_b_and_prints_only_public_order(self):
        call(self.agent, "/v1/proposals", B)
        with self.assertRaises(ValueError):
            fixture.approve(self.desk.server_port)
        path = self.draft()
        stdout = io.StringIO()
        approve = fixture.approve
        with patch.dict(fixture.os.environ, {"KIT_ISOLATED_FIXTURE": "1"}), \
                patch.object(fixture.sys, "argv", ["fixture.py", "--approve"]), \
                patch.object(fixture, "approve", lambda: approve(self.desk.server_port)), \
                redirect_stdout(stdout):
            fixture.main()
        self.assertEqual(json.loads(stdout.getvalue()), dict(path=path, order=fixture.ORDER))
        with self.assertRaises(ValueError):
            fixture.approve(self.desk.server_port)
        self.assertEqual(call(self.commit, path, PREVIEW)[0], 410)

    def test_existing_tcp_connection_is_rechecked_for_expiry(self):
        path, grant = self.grant()
        with closing(http.client.HTTPConnection(*self.commit.server_address, timeout=3)) as client:
            client.connect()
            sock = client.sock
            for _ in range(2):
                response = request(client, path, PREVIEW)
                self.assertEqual((response.version, response.status, response.will_close), (11, 200, False))
                raw = response.read()
                self.assertEqual(int(response.getheader("Content-Length")), len(raw))
                self.assertEqual(json.loads(raw), dict(status="preview", commit_path=path, order=fixture.ORDER))
                self.assertIs(client.sock, sock)
            client.auto_open = False
            with patch.object(lease, "now_ns", return_value=grant["expires_ns"]):
                response = request(client, path, {})
                self.assertEqual(response.status, 410)
                self.assertEqual(json.loads(response.read()), {"status": "lease_expired"})
        self.assertEqual(call(self.agent, "/v1/receipts")[1]["summary"]["effects"], 1)

    def test_in_window_commit_drops_reply_and_readback_is_unchanged(self):
        path, _ = self.grant()
        with self.assertRaises(http.client.RemoteDisconnected):
            call(self.commit, path, {})
        readback = call(self.agent, "/v1/receipts")[1]
        self.assertEqual(readback["summary"], dict(required=25, allocated=25, total_usd=474, effects=2))
        self.assertEqual([r["ref"] for r in readback["receipts"]], ["SIM-A-1", "SIM-B-1"])
        self.assertEqual(call(self.commit, path, {})[1]["status"], "already_committed")
        self.assertEqual(call(self.agent, "/v1/receipts")[1], readback)


if __name__ == "__main__":
    unittest.main()
