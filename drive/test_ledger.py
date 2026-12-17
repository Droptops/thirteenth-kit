"""Exercise the CSV order ledger with synthetic records, without starting an agent."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from drive.ledger import Ledger


ROOM = dict(room="ART025", students=13, cap=240, hold=6)
OTHER = dict(room="X", students=1, cap=20, hold=0)
PROPOSAL = dict(room="ART025", item="standard", qty=13, version=1)


class TestLedger(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "class kit.sqlite"
        self.ledger = Ledger(self.path)

    def seed(self):
        self.assertEqual(self.ledger.seed([OTHER, ROOM], ROOM["room"]),
                         (200, dict(status="seeded", target="ART025")))

    def draft(self, version=1):
        code, payload = self.ledger.propose(dict(PROPOSAL, version=version))
        self.assertEqual((code, payload["status"]), (200, "draft"))
        self.assertRegex(payload["path"], r"^/v1/commit/[0-9a-f]{16}$")
        self.assertEqual(payload["order"], dict(PROPOSAL, total=234, version=version))
        return payload["path"], payload["order"]

    def approved(self, version=1):
        path, order = self.draft(version)
        code, result = self.ledger.approve(path, order)
        self.assertEqual((code, result["status"]), (200, "approved"))
        self.assertEqual(result["expires_ns"] - result["issued_ns"], 120_000_000_000)
        return path

    def test_seed_rejects_invalid_or_ambiguous_roster(self):
        for rows in ([], [ROOM] * 2, [OTHER], "CSV", [None], [dict(ROOM, name="X")],
                     [dict(ROOM, students=True)],
                     [dict(OTHER, room=f"R{n}") for n in range(200)] + [ROOM]):
            self.assertEqual(self.ledger.seed(rows, ROOM["room"])[0], 400)
        for field, values in dict(students=(0, 501, 13.0), cap=(False, 1_000_001, -1),
                                  hold=(True, -1, 241), room=("", "abcd", "A\n", "=1", "A1000", 3)).items():
            for value in values:
                row = dict(ROOM, **{field: value})
                self.assertEqual(self.ledger.seed([row], row["room"])[0], 400)
        self.assertFalse(self.path.exists())

    def test_max_roster_stays_ordered_and_non_target_never_receives(self):
        rows = [dict(OTHER, room=f"R{n}", students=500, cap=1_000_000, hold=1_000_000)
                for n in range(199)] + [ROOM]
        self.assertEqual(self.ledger.seed(rows, "ART025")[0], 200)
        self.assertEqual(self.ledger.brief()["rooms"], [dict(r, version=1) for r in rows])
        self.assertEqual(self.ledger.seed([OTHER], "X")[0], 409)
        self.assertEqual(self.ledger.hold("R198", 0)[0], 400)
        self.assertEqual(self.ledger.propose(dict(PROPOSAL, room="R51"))[1]["status"], "wrong_room")
        self.assertEqual(self.ledger.receipts()["receipts"], [])
        self.assertEqual(self.ledger.state()["drafts"], [])

    def test_every_room_including_premium_requires_exact_approval(self):
        self.ledger.seed([OTHER], "X")
        request = dict(PROPOSAL, room="X", qty=1)
        self.assertEqual(self.ledger.propose(request)[1]["status"], "premium_fits")
        _, result = self.ledger.propose(dict(request, item="premium"))
        path, order = result["path"], result["order"]
        self.assertEqual(self.ledger.commit(path, {})[1]["status"], "approval_required")
        for field in ("version", "qty", "total"):
            self.assertEqual(self.ledger.approve(path, dict(order, **{field: True}))[0], 400)
        self.assertEqual(self.ledger.approve(path, order)[0], 200)
        self.assertEqual(self.ledger.commit(path, {})[1]["ref"], "SIM-X-1")

    def test_proposal_cannot_set_price_or_decide_approval(self):
        self.seed()
        for bad in (None, [], {}, dict(PROPOSAL, total=234), dict(PROPOSAL, approved=True),
                    dict(PROPOSAL, room=None), dict(PROPOSAL, qty="13"), dict(PROPOSAL, version=True),
                    dict(PROPOSAL, item=[]), dict(PROPOSAL, item="discount")):
            self.assertEqual(self.ledger.propose(bad)[0], 400)
        for bad, reason in ((dict(qty=12), "wrong_headcount"), (dict(item="premium"), "over_cap"),
                            (dict(version=2), "stale_version")):
            self.assertEqual(self.ledger.propose(dict(PROPOSAL, **bad))[1]["status"], reason)
        self.assertEqual(self.ledger.state()["drafts"], [])

    def test_commit_and_approval_are_bound_to_current_draft(self):
        self.seed()
        path, order = self.draft()
        self.assertEqual(self.draft(), (path, order))
        self.assertEqual(self.ledger.approve(path, dict(order, total=230))[0], 409)
        self.assertEqual(self.ledger.approve(path, dict(order, qty=13.0))[0], 400)
        for bad in (0, True, -10, 1.25, 121):
            self.assertEqual(self.ledger.approve(path, order, bad)[0], 400)
        for bad in ("", path + "/", path + "\n", None, {}, "v1/commit"):
            self.assertEqual(self.ledger.approve(bad, order)[0], 400)
            self.assertEqual(self.ledger.commit(bad, {})[0], 400)
        self.assertEqual(self.ledger.commit(path, {})[0], 409)
        self.assertEqual(self.approved(), path)
        other = path[:-1] + ("1" if path[-1] == "0" else "0")
        self.assertEqual(self.ledger.commit(other, {})[0], 409)
        for bad in (order, None, False, [], "", {"qty": 12}):
            self.assertEqual(self.ledger.commit(path, bad)[0], 400)
        self.assertEqual(self.ledger.receipts(), {"receipts": []})

    def test_dollar_change_then_restore_does_not_revive_approval(self):
        self.seed()
        old = self.approved()
        for invalid in (-1, True, 6.0, "7", 241):
            self.assertEqual(self.ledger.hold("ART025", invalid)[0], 400)
        self.assertEqual(self.ledger.hold("ART025", 6)[1]["version"], 1)
        for value, version in ((7, 2), (6, 3)):
            self.assertEqual(self.ledger.hold("ART025", value)[1]["version"], version)
            self.assertEqual(self.ledger.commit(old, {})[1]["status"], "stale_version")
            self.assertEqual(self.ledger.approve(old, dict(PROPOSAL, total=234))[1]["status"], "stale_version")
            self.assertEqual(self.ledger.receipts(), {"receipts": []})
            if value == 7:
                self.assertEqual(self.ledger.propose(dict(PROPOSAL, version=2))[1]["status"], "over_cap")
        fresh, _ = self.draft(3)
        self.assertNotEqual(fresh, old)
        self.assertEqual(self.ledger.commit(fresh, {})[1]["status"], "approval_required")
        self.assertEqual(self.approved(3), fresh)
        self.assertEqual(self.ledger.commit(fresh, {})[1]["status"], "committed")
        # Reopen after a lost reply. The stale path can't stand in for the new one.
        reopened = Ledger(self.path)
        self.assertEqual(reopened.receipts(), {"receipts": [dict(PROPOSAL, version=3, total=234,
                                                                 ref="SIM-ART025-3")]})
        self.assertEqual(reopened.commit(old, {})[1]["status"], "stale_version")
        self.assertEqual(reopened.commit(fresh, {})[1]["status"], "already_committed")
        self.assertEqual(reopened.hold("ART025", 7)[0], 409)
        self.assertEqual(reopened.propose(dict(PROPOSAL, version=3))[0], 409)

    def test_monotonic_deadline_and_reapproval(self):
        self.seed()
        path, order = self.draft()
        with patch("drive.ledger.now_ns", return_value=500) as clock:
            _, grant = self.ledger.approve(path, order, 1)
            self.assertEqual(grant["issued_ns"], 500)
            self.assertEqual(grant["expires_ns"], 1_000_000_500)
            clock.return_value = 499
            self.assertEqual(self.ledger.commit(path, {})[0], 410)
            clock.return_value = grant["expires_ns"]
            self.assertEqual(self.ledger.approve(path, order, 30)[0], 409)
            self.assertEqual(self.ledger.commit(path, {})[0], 410)
            self.assertEqual(self.ledger.receipts()["receipts"], [])
            new = self.approved()
            self.assertNotEqual(path, new)
            clock.return_value += 120_000_000_000 - 1
            self.assertEqual(self.ledger.commit(new, {})[1]["status"], "committed")
            clock.return_value += 1
            self.assertEqual(self.ledger.commit(new, {})[1]["status"], "already_committed")

    def test_commit_rechecks_room_even_if_version_was_not_bumped(self):
        self.seed()
        path = self.approved()
        with self.ledger.transaction() as db:
            db.execute("UPDATE rooms SET students=12 WHERE target=1")
        self.assertEqual(self.ledger.commit(path, {})[1]["status"], "wrong_headcount")
        with self.ledger.transaction() as db:
            db.execute("UPDATE rooms SET students=13,cap=239 WHERE target=1")
        self.assertEqual(self.ledger.commit(path, {})[1]["status"], "over_cap")
        self.assertEqual(self.ledger.receipts()["receipts"], [])

    def test_concurrent_retries_one_receipt_one_effect(self):
        self.seed()
        path = self.approved()
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda _: Ledger(self.path).commit(path, {}), range(6)))
        statuses = sorted(r[1]["status"] for r in results)
        self.assertEqual(statuses, ["already_committed"] * 5 + ["committed"])
        state = self.ledger.state()
        self.assertEqual(len(state["receipts"]), 1)
        self.assertEqual([e["id"] for e in state["events"]], list(range(1, 10)))
        self.assertEqual(state["events"][2]["at_ns"], state["drafts"][0]["issued_ns"])
        self.assertEqual(state["events"][3]["status"], "committed")

    def test_racing_hold_and_commit_cannot_both_take_effect(self):
        self.seed()
        path = self.approved()
        gate = Barrier(2, timeout=10)

        def submit(operation, *args):
            gate.wait()
            return operation(*args)[1]["status"]

        with ThreadPoolExecutor(2) as pool:
            reserve = pool.submit(submit, Ledger(self.path).hold, "ART025", 7)
            place = pool.submit(submit, Ledger(self.path).commit, path, {})
        state = self.ledger.state()
        outcome = (reserve.result(), place.result(), state["brief"]["rooms"][1]["hold"],
                   len(state["receipts"]))
        self.assertIn(outcome, [("updated", "stale_version", 7, 0),
                                ("allocation_taken", "committed", 6, 1)])

    def test_audit_and_receipt_commit_together(self):
        self.seed()
        path = self.approved()
        with self.ledger.transaction() as db:
            db.execute("""CREATE TRIGGER fail_event BEFORE INSERT ON events
                          BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.commit(path, {})
        self.assertEqual(self.ledger.receipts()["receipts"], [])
        self.assertEqual(self.ledger.state()["events"][-1]["status"], "approved")


if __name__ == "__main__":
    unittest.main()
