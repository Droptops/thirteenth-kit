"""Local SQLite, loopback and a controllable monotonic clock. No sandbox required."""

from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import sqlite3
from threading import Event
from unittest.mock import patch

if __package__:
    from . import lease
    from .test_server import A, B, DRAFT, HTTPCase, serving
else:
    import lease
    from test_server import A, B, DRAFT, HTTPCase, serving


PREVIEW = {"preview": True}
DENIED = (410, {"status": "lease_expired"})


class LeaseTests(HTTPCase):
    def start(self):
        self.folder = self.db.with_suffix(".lease")
        self.context = serving(self.db, agent_port=0, operator_port=0, gated=True, lease_dir=self.folder)
        self.agent, self.desk = self.context.__enter__()
        self.ledger = self.agent.ledger
        self.origin = f"http://127.0.0.1:{self.desk.server_port}"
        self.assertEqual(self.submit(A), (200, "committed"))
        self.path = self.call("/v1/proposals", B)[1]["commit_path"]
        self.csrf = self.state()["csrf"]

    def grant(self):
        self.assertEqual(self.approve()[0], 200)
        return lease.arm(self.folder, self.path, ttl_seconds=32)

    def test_only_approved_route_arms_once(self):
        with self.assertRaises(ValueError):
            lease.arm(self.folder, self.path, 32)
        self.assertEqual(self.approve()[0], 200)
        other = self.path[:-1] + ("a" if self.path[-1] != "a" else "b")
        for path, ttl in [(other, 32), (self.path, True), (self.path, 0), (self.path, 91)]:
            with self.assertRaises(ValueError):
                lease.arm(self.folder, path, ttl)
        self.assertEqual(self.call(self.path, {}), DENIED)
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(lease.arm, self.folder, self.path, 90) for _ in range(2)]
        self.assertCountEqual([type(c.exception()) for c in calls], [type(None), ValueError])
        self.assertEqual(self.call(other, {}), DENIED)
        self.assertEqual(self.call(self.path, PREVIEW)[0], 200)

    def test_preview_then_exactly_one_live_effect(self):
        grant = self.grant()
        self.assertEqual(grant["expires_ns"] - grant["issued_ns"], 32_000_000_000)
        for data in ({"preview": 1}, {"preview": False}, {"preview": True, "qty": 13},
                     b'{"preview":true,"preview":true}', b'null'):
            self.assertEqual(self.call(self.path, data)[0], 400)
        for _ in range(2):
            self.assertEqual(self.call(self.path, PREVIEW),
                             (200, dict(status="preview", order=DRAFT, commit_path=self.path)))
        self.assertEqual(self.state()["summary"]["effects"], 1)
        with self.assertRaises(http.client.RemoteDisconnected):
            self.call(self.path, {})
        self.assertEqual(self.call(self.path, {})[1]["status"], "already_committed")
        self.assertEqual(self.state()["summary"], dict(required=25, allocated=25, total_usd=474, effects=2))

    def test_deadline_inclusive_for_denials(self):
        end = self.grant()["expires_ns"]
        with patch.object(lease, "now_ns", return_value=end - 1) as clock:
            self.assertEqual(self.call(self.path, PREVIEW)[0], 200)
            clock.return_value = end
            self.assertEqual(self.call(self.path, PREVIEW), DENIED)
            self.assertEqual(self.call(self.path, {}), DENIED)
        # Moving the test clock back cannot revive the grant.
        self.assertEqual(self.call(self.path, {}), DENIED)
        state = self.state()
        self.assertEqual([(e["action"], e["status"]) for e in state["events"][-3:]],
                         [(a, "lease_expired") for a in ("preview", "commit", "commit")])
        self.assertEqual(state["summary"]["effects"], 1)

    def test_expiry_while_waiting_for_sqlite_writer(self):
        end = self.grant()["expires_ns"]
        waiting = Event()
        connect = sqlite3.connect

        def observe(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_trace_callback(lambda sql: waiting.set() if sql == "BEGIN IMMEDIATE" else None)
            return db

        with patch.object(lease, "now_ns", return_value=end - 1) as clock, ThreadPoolExecutor(1) as pool:
            with self.ledger.transaction(), patch.object(sqlite3, "connect", observe):
                pending = pool.submit(self.call, self.path, {})
                self.assertTrue(waiting.wait(3))
                clock.return_value = end
            self.assertEqual(pending.result(), DENIED)
        self.assertEqual(self.state()["events"][-1]["action"], "commit")
        self.assertEqual(self.state()["summary"]["effects"], 1)

    def expire_during_write(self, live_checks):
        end = self.grant()["expires_ns"]
        with patch.object(lease, "now_ns", side_effect=[end - 1] * live_checks + [end]):
            self.assertEqual(self.call(self.path, {}), DENIED)
        state = self.state()
        self.assertEqual(state["summary"]["effects"], 1)
        self.assertEqual(state["classes"][1]["status"], "approved")
        self.assertEqual([(e["action"], e["status"]) for e in state["events"]
                          if e["action"] in ("commit", "reply")], [("commit", "lease_expired")])

    def test_expiry_at_insert(self):
        self.expire_during_write(1)

    def test_expiry_after_insert_rolls_back(self):
        self.expire_during_write(2)

    def test_missing_mutated_and_replayed_files(self):
        for i, change in enumerate(("missing", "shorter", "longer", "corrupt", "session")):
            with self.subTest(change=change):
                folder = self.db.parent / f"dir{i}"
                ledger = lease.LeasedLedger(self.db.with_suffix(f".db{i}"), folder)
                path = ledger.propose(B)[1]["commit_path"]
                ledger.approve(DRAFT)
                grant = lease.arm(folder, path, 32)
                file = folder / ("session.json" if change == "session" else "lease.json")
                original = file.read_bytes()
                if change == "missing":
                    file.unlink()
                elif change in ("shorter", "longer"):
                    grant["expires_ns"] += 1 if change == "longer" else -1
                    file.write_bytes(json.dumps(grant).encode())
                else:
                    file.write_bytes(b"{}")
                self.assertEqual(ledger.commit(path, {})[:2], DENIED)
                file.write_bytes(original)
                self.assertEqual(ledger.commit(path, {})[:2], DENIED)
                self.assertEqual(ledger.state()["summary"]["effects"], 0)

    def test_stale_draft_and_replacement_cannot_use_lease(self):
        self.grant()
        with self.ledger.transaction() as db:
            db.execute("UPDATE classes SET hold_usd=7 WHERE classroom='B'")
            db.execute("UPDATE classes SET hold_usd=0 WHERE classroom='B'")
        new_path = self.call("/v1/proposals", B)[1]["commit_path"]
        self.csrf = self.state()["csrf"]
        self.assertEqual(self.approve()[0], 200)
        self.assertNotEqual(self.path, new_path)
        self.assertEqual(self.call(new_path, {}), DENIED)
        self.assertEqual(self.call(self.path, PREVIEW), DENIED)
        self.assertEqual(self.call(self.path, {}), DENIED)
        self.assertEqual(self.state()["summary"]["effects"], 1)

    def test_restart_or_downgrade_fails_closed(self):
        self.grant()
        self.context.__exit__(None, None, None)
        for gated, folder in [(True, self.folder), (True, self.folder.with_suffix(".new")),
                              (True, None), (False, self.folder), (False, None)]:
            with self.assertRaises(ValueError), serving(self.db, agent_port=0, operator_port=0,
                                                       gated=gated, lease_dir=folder):
                self.fail("unexpected restart")
        with self.assertRaises(sqlite3.Error):
            lease.Ledger(self.db, gated=True).commit(self.path, {})
        self.assertEqual(self.ledger.state()["summary"]["effects"], 1)
