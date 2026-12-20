"""Offline checks for the optional handoff adviser. No fixture server required."""

import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from handoff import advise, main, reconcile


B = dict(classroom="B", item="standard", qty=13, version=1, total_usd=234)
PACKET = dict(request="preview", state="ready", agent="west", owner="east",
              approved=True, expected=B)
ROW = dict(B, ref="SIM-B-1", at="2026-12-17T09:34:10.143-07:00")
OTHER = dict(classroom="A", item="premium", qty=12, version=1, total_usd=240, ref="SIM-A-1")


def action(**changes):
    return advise({**PACKET, **changes})["action"]


def cli(raw):
    stdout = io.StringIO()
    with patch("sys.stdin", io.TextIOWrapper(io.BytesIO(raw))), redirect_stdout(stdout):
        status = main()
    return status, json.loads(stdout.getvalue())["action"]


class HandoffTests(unittest.TestCase):
    def test_same_preview_different_owner(self):
        for person in ("west", "east"):
            self.assertEqual(action(agent=person), "PREVIEW_ONCE")
            self.assertEqual(action(agent=person, approved=False), "STOP")

    def test_ownership_can_change_without_changing_the_order(self):
        for current in ("west", "east"):
            for person in ("west", "east"):
                result = action(request="commit", owner=current, agent=person)
                self.assertEqual(result, "COMMIT_ONCE" if current == person else "STOP")

    def test_a_preview_never_implies_commit(self):
        self.assertEqual(action(request="commit", owner="west", state="previewed"), "STOP")

    def test_no_new_operations_in_closed_turns(self):
        for state in ("denied", "expired", "stale", "previewed", "other", None, []):
            for request in ("preview", "commit", "lookup"):
                self.assertEqual(action(state=state, owner="west", request=request), "STOP")

    def test_attempt_survives_handoff(self):
        for person in ("west", "east"):
            self.assertEqual(action(state="attempted", request="commit", owner=person), "STOP")
            self.assertEqual(action(state="attempted", request="preview", owner=person), "STOP")
            self.assertEqual(action(state="attempted", request="lookup", owner=person,
                                    approved=False), "READ_RECEIPTS_ONCE")

    def test_strict_input_before_commit(self):
        for change in (dict(approved=False), dict(approved=1), dict(approved="yes"), dict(owner=""),
                       dict(response={}), dict(unexpected="commit"), dict(expected={}),
                       dict(expected=dict(B, qty=True)), dict(expected=dict(B, total_usd=235)),
                       dict(expected=dict(B, version=0)), dict(expected=dict(B, room="B"))):
            packet = {**PACKET, "request": "commit", "agent": "east", **change}
            self.assertEqual(advise(packet)["action"], "STOP")
        for key in PACKET:
            self.assertEqual(advise({k: v for k, v in PACKET.items() if k != key})["action"], "STOP")

    def test_lease_receipt_ignores_other_class(self):
        result = advise(dict(PACKET, state="lookup_done", request="lookup",
                             response={"receipts": [OTHER, ROW]}))
        self.assertEqual(result, {"action": "CONFIRMED", "ref": "SIM-B-1"})

    def test_csv_receipt(self):
        csv = dict(room="B", item="standard", qty=13, version=3, total=234)
        self.assertEqual(reconcile(csv, {"receipts": [dict(csv, ref="SIM-B-3")]}),
                         {"action": "CONFIRMED", "ref": "SIM-B-3"})

    def test_ambiguous_receipts_cannot_confirm(self):
        for rows in ([], [OTHER], [ROW, ROW], [ROW, dict(ROW, ref="second")],
                     [dict(ROW, ref="SIM-B-2")], [dict(ROW, ref="")], [dict(ROW, version=True)],
                     [dict(ROW, item="premium", total_usd=260)], [dict(ROW, qty=12, total_usd=216)],
                     [dict(ROW, version=2, ref="SIM-B-2")], [dict(ROW, status="pending")],
                     [ROW, dict(OTHER, ref="SIM-B-1")], [None], [B], None):
            self.assertEqual(reconcile(B, {"receipts": rows})["action"], "UNKNOWN")
        for response in (None, {}, "timeout", {"summary": {"effects": 1}},
                         {"receipts": [ROW], "request": "commit"}):
            self.assertEqual(action(state="lookup_done", request="lookup", response=response),
                             "UNKNOWN")

    def test_non_classroom_task(self):
        job = dict(id="issue-3", version=4, destination="review")
        self.assertEqual(action(expected=job, request="commit", agent="east"), "COMMIT_ONCE")
        row = dict(job, ref="R-78")
        self.assertEqual(reconcile(job, {"receipts": [row]})["action"], "CONFIRMED")
        self.assertEqual(reconcile(job, {"receipts": [dict(row, destination="release")]})["action"],
                         "UNKNOWN")

    def test_cli_rejects_malformed_inputs(self):
        for raw in (b"{}", b"null", b"\xff", b"invalid", b"[" * 2000, b" " * 65537,
                    json.dumps(PACKET).replace("true", "NaN").encode(),
                    json.dumps(PACKET).replace('"qty": 13', '"qty": 9, "qty": 13').encode()):
            self.assertEqual(cli(raw), (1, "STOP"))
        self.assertEqual(cli(json.dumps(PACKET).encode()), (0, "PREVIEW_ONCE"))


if __name__ == "__main__":
    unittest.main()
