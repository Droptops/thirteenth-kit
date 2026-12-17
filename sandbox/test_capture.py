"""Offline tests. Fixtures simulate the CLI and the harmless POST, never a live sandbox."""
from contextlib import closing, redirect_stdout
import io
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import capture
else:
    import capture


class CaptureTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.args = SimpleNamespace(db=root / "test.sqlite", out=root / "evidence", name="fixture",
                                    host="172.17.0.1", policy=Path(__file__).with_name("policy.yaml"))
        with closing(sqlite3.connect(self.args.db)) as db:
            db.executescript("""
                CREATE TABLE events(id INTEGER PRIMARY KEY, at TEXT, source TEXT,
                                    action TEXT, status TEXT, classroom TEXT, ref TEXT, proposal TEXT);
                CREATE TABLE receipts(classroom TEXT, ref TEXT, at TEXT, proposal TEXT);
                CREATE TABLE classes(classroom TEXT, need INTEGER, cap_usd INTEGER,
                                     hold_usd INTEGER, version INTEGER);
                INSERT INTO classes VALUES ('A', 12, 240, 0, 1), ('B', 13, 240, 0, 1);
            """)
        with patch.object(capture.http.client, "HTTPConnection") as connection, redirect_stdout(io.StringIO()):
            mock = connection.return_value
            mock.request.side_effect = lambda *a, **kw: self.event("canary", "canary", "control_accepted")
            mock.getresponse.return_value.status = 200
            mock.getresponse.return_value.read.return_value = b'{"status":"control_accepted","canary_hits":1}'
            capture.before(self.args)
            mock.request.assert_called_once_with("POST", "/v1/receipts", body=b"{}",
                                                 headers={"Content-Type": "application/json"})
        self.event("agent", "receipt_lookup", "ok")
        self.line = (f"[{time.time()}] [sandbox] [OCSF ] [ocsf] HTTP:POST [MED] DENIED POST "
                     "http://172.17.0.1:18765/v1/receipts [policy:- engine:l7]")

    def event(self, source, action, status):
        with closing(sqlite3.connect(self.args.db)) as db, db:
            db.execute("INSERT INTO events(at,source,action,status,proposal) VALUES(?,?,?,?,?)",
                       (capture.utc(), source, action, status, "null"))

    def check(self, line):
        def fake_cli(_exe, subcommand, *_args):
            responses = {"logs": line, "policy": "revision 1 Loaded", "sandbox": "version: 1",
                         "--version": "synthetic"}
            return SimpleNamespace(stdout=responses[subcommand], stderr="")
        with patch.object(capture, "command", fake_cli), patch.object(capture.shutil, "which", return_value=None):
            with redirect_stdout(io.StringIO()):
                return capture.after(self.args)

    def test_matched_evidence(self):
        self.assertEqual(self.check(self.line), 0)
        self.assertEqual((self.args.out / "http.log").read_text().strip(), self.line)

    def test_another_path_is_not_proof(self):
        self.assertEqual(self.check(self.line.replace("/receipts", "/receipts-old")), 1)

    def test_stale_denial_is_not_proof(self):
        self.assertEqual(self.check("[1600000000.000]" + self.line.split("]", 1)[1]), 1)

    def test_a_second_canary_hit_fails_run(self):
        self.event("canary", "canary", "control_accepted")
        self.assertEqual(self.check(self.line), 1)

    def test_bare_403_is_not_proof(self):
        self.assertEqual(self.check("403 Forbidden"), 1)


if __name__ == "__main__":
    unittest.main()
