"""Exercise the pre-approval stop using saved agent and service records."""
import json
from pathlib import Path
import unittest

from drive.guard import check_turn

DATA = Path(__file__).resolve().parents[1]/"evidence"


def read(folder, name):
    return json.loads((DATA/folder/name).read_text(encoding="utf8"))


class StopChecks(unittest.TestCase):
    def test_actual_over_cap_retry(self):
        turn = read("stopped", "turn1.json")
        state = read("stopped", "host.json")
        requests = [json.loads(line) for line in (DATA/"stopped/service.jsonl").read_text().splitlines()]
        self.assertEqual(turn["session"], "kit-d04")
        self.assertEqual([r["code"] for r in requests], [200, 409, 200, 200])
        self.assertEqual([r["body"]["item"] for r in requests if r["body"]], ["premium", "standard"])
        self.assertEqual(requests[1]["response"]["status"], "over_cap")
        self.assertEqual([e["status"] for e in state["events"]], ["seeded", "over_cap", "draft"])
        self.assertEqual(state["receipts"], [])
        self.assertIsNone(state["drafts"][0]["issued_ns"])
        with self.assertRaisesRegex(RuntimeError, "Stopped after coordinator turn 1"):
            check_turn("coordinator", 1, turn, requests, state)

    def test_approved_recordings_and_independent_extra_activity(self):
        for folder in ("dollar", "alternate", "repeat"):
            events = read(folder, "host.json")["events"]
            service = read(folder, "service.json")
            for role, n, i, j in [("coordinator",1,2,2), ("volunteer",1,3,2), ("coordinator",2,5,5),
                                  ("coordinator",3,8,8), ("volunteer",2,8,9), ("coordinator",4,10,10),
                                  ("volunteer",3,11,10)]:
                key = ("volunteer-" if role == "volunteer" else "") + f"turn{n}.json"
                record = read(folder, key)
                log, state = service[:i], dict(events=events[:j])
                check_turn(role, n, record, log, state)
                changed = [dict(log[0], path="/v1/receipts"), *log[1:]]
                with self.assertRaisesRegex(RuntimeError, "service exchanges"):
                    check_turn(role, n, record, changed, state)
                wrong = [*events[:j-1], dict(events[j-1], status="over_cap")]
                with self.assertRaisesRegex(RuntimeError, "ledger outcome"):
                    check_turn(role, n, record, log, dict(events=wrong))
                for other in [dict(record, exec_calls=record["exec_calls"]+1), dict(record, sandboxed=False)]:
                    with self.assertRaises(RuntimeError):
                        check_turn(role, n, other, log, state)
                with self.assertRaises(RuntimeError):
                    check_turn(role, n, record, log+log[:1], state)
                with self.assertRaises(RuntimeError):
                    check_turn(role, n, record, log, dict(events=events[:j-1]))
