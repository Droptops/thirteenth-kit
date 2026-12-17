"""Exercise the offline checker on copies and the loopback viewer with synthetic events."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from io import StringIO
import json
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from drive.board import Board
from drive.check import check
from drive.view import watch


class CheckTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = copytree(ROOT / "evidence/dollar", Path(tmp.name) / "trial")

    def read(self, name):
        return json.loads((self.folder / name).read_bytes())

    def reject(self, name, changed):
        path = self.folder / name
        original = path.read_bytes()
        try:
            path.write_text(json.dumps(changed), encoding="utf8")
            with self.assertRaises(ValueError):
                check(self.folder)
        finally:
            path.write_bytes(original)

    def test_saved_run(self):
        report = check(self.folder)
        self.assertTrue(report["passed"])
        self.assertEqual(report["receipt"], "SIM-B-3")
        self.assertEqual(report["shortfall_usd"], 1)

    def test_timeline_matches_evidence(self):
        self.reject("board.json", self.read("board.json")[:-1])
        for step, field, value in [
            ("roster", "proof", "CSV   B,13,240,0"),
            ("draft", "total", 233),
            ("short", "hold", 6),
            ("short", "receipt", "SIM-B-1"),
            ("restore", "version", 1),
            ("still_stale", "proof", "HTTP 200 committed"),
            ("approved", "path", self.read("run.json")["old_path"]),
            ("denied", "decision", "allow"),
            ("committed", "actor", "Volunteer"),
            ("recovered", "proof", "GET /v1/receipts   SIM-B-1"),
            ("packed", "qty", 12),
            ("verified", "sec", 0),
        ]:
            with self.subTest(step=step, field=field):
                board = self.read("board.json")
                row, = [entry for entry in board if entry["step"] == step]
                self.assertNotEqual(row[field], value)
                row[field] = value
                self.reject("board.json", board)

    def retime(self, step, at):
        # Keep elapsed time consistent so this tests the claimed chronology.
        board = self.read("board.json")
        row, = [entry for entry in board if entry["step"] == step]
        row["at"] = at.isoformat(timespec="milliseconds")
        row["sec"] = round((at - datetime.fromisoformat(board[0]["at"])).total_seconds(), 3)
        return board

    def test_waits_for_agent_turn(self):
        for step, turn in [("draft", "turn1"), ("stale", "turn2"),
                           ("still_stale", "turn3"), ("committed", "turn4"),
                           ("denied", "volunteer-turn2"), ("packed", "volunteer-turn3")]:
            with self.subTest(step=step):
                end = datetime.fromisoformat(self.read(turn + ".json")["end"])
                self.reject("board.json", self.retime(step, end - timedelta(milliseconds=1)))

    def test_waits_for_open_shell_grant_and_restore(self):
        lines = (self.folder / "revisions-4.txt").read_text(encoding="utf8").splitlines()
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        times = {int(v): int(ms) for v, _, _, ms in (s.split() for s in lines[1:])}
        for step, revision in [("approval", 2), ("approved", 3), ("recovered", 4)]:
            with self.subTest(step=step):
                early = epoch + timedelta(milliseconds=times[revision] - 1)
                self.reject("board.json", self.retime(step, early))

    def test_verification_deadline(self):
        end = datetime.fromisoformat(self.read("run.json")["end"])
        deadline = end + timedelta(seconds=30)
        self.reject("board.json", self.retime("verified", deadline + timedelta(milliseconds=1)))
        (self.folder / "board.json").write_text(json.dumps(self.retime("verified", deadline)), encoding="utf8")
        self.assertTrue(check(self.folder)["passed"])

    def test_short_snapshot_and_summary(self):
        early = self.read("short.json")
        self.reject("short.json", dict(early, receipts=self.read("host.json")["receipts"]))
        self.reject("short.json", dict(early, events=early["events"][:-1]))
        self.reject("short.json", dict(early, brief=self.read("host.json")["brief"]))
        self.reject("summary.json", dict(self.read("summary.json"), shortfall_usd=True))

    def test_policy_reports_and_limits(self):
        proof = "policy-3.yaml.proof.json"
        self.reject(proof, self.read("policy-2.yaml.proof.json"))
        self.reject(proof, dict(self.read(proof), result="exceeds_boundary"))
        name = "volunteer-policy-1.yaml.proof.json"
        self.reject(name, dict(self.read(name), coverage={"domains": ["filesystem"]}))
        (self.folder / "policy-2.yaml.limit").write_bytes((self.folder / "policy-3.yaml.limit").read_bytes())
        with self.assertRaises(ValueError):
            check(self.folder)

    def test_expected_model_applies_to_both_sessions(self):
        alias = "local/test-model"
        for path in self.folder.glob("*turn*.json"):
            path.write_text(json.dumps(dict(self.read(path.name), model=alias)), encoding="utf8")
        with self.assertRaises(ValueError):
            check(self.folder)
        self.assertTrue(check(self.folder, model=alias)["passed"])
        path = self.folder / "volunteer-turn3.json"
        path.write_text(json.dumps(dict(self.read(path.name), model="other")), encoding="utf8")
        with self.assertRaises(ValueError):
            check(self.folder, model=alias)

    def test_failed_check_never_announces_verified(self):
        host, run = self.read("host.json"), self.read("run.json")
        rooms = host["brief"]["rooms"]
        row, = [r for r in rooms if r["room"] == run["target"]]
        model = self.read("turn1.json")["model"]
        board = Board(self.folder, row, host["drafts"][0]["order"], len(rooms), run, model)
        timeline = self.read("board.json")
        (self.folder / "board.json").unlink()
        board.events = timeline[:-1]
        board.published = timeline[:-1]
        (self.folder / "summary.json").write_text("{}")
        with patch("drive.board.utc", return_value=timeline[-1]["at"]), redirect_stdout(StringIO()) as output:
            with self.assertRaisesRegex(ValueError, "summary"):
                board.emit("verified", host, "")
        self.assertEqual(board.published, timeline[:-1])
        self.assertFalse((self.folder / "board.json").exists())
        self.assertEqual(output.getvalue(), "")


class ViewerTests(unittest.TestCase):
    def test_read_only_live_feed(self):
        events = []
        with redirect_stdout(StringIO()):
            server = watch(events)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.assertEqual(server.server_address[0], "127.0.0.1")

        def request(path, headers=None, method="GET"):
            conn = HTTPConnection(*server.server_address, timeout=2)
            try:
                conn.request(method, path, headers=headers or {})
                reply = conn.getresponse()
                if reply.status == 200:
                    self.assertEqual(reply.getheader("Cache-Control"), "no-store")
                return reply.status, reply.read()
            finally:
                conn.close()

        # A browser can preconnect before requesting any particular asset.
        idle = HTTPConnection(*server.server_address, timeout=2)
        self.addCleanup(idle.close)
        idle.connect()
        for path in ("drive/index.html?live", "drive/board.js", "drive/board.css",
                     "web/gift.svg", "web/winter.svg"):
            with self.subTest(path=path):
                self.assertEqual(request("/" + path), (200, (ROOT / path.split("?")[0]).read_bytes()))
        feed = "/drive/board.json"
        self.assertEqual(request(feed), (200, b"[]"))
        events.append({"step": "roster", "target": "R17"})
        status, body = request(feed)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), events)
        self.assertEqual(request(feed, {"Host": "example.invalid"})[0], 403)
        self.assertIn(request(feed, method="POST")[0], (405, 501))
        self.assertEqual(request(feed), (200, body))
        for path in ("/", "/drive/run.py", "/evidence/dollar/host.json"):
            self.assertEqual(request(path)[0], 404)


if __name__ == "__main__":
    unittest.main()
