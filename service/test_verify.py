"""Synthetic verifier fixtures only. No live OpenClaw or OpenShell traffic."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify import POLICY, verify

IP = "172.17.0.1"
ROOT = f"{IP}:18765/v1"
BASE = 1797471500


def at(second):
    return datetime.fromtimestamp(BASE + second, timezone.utc).isoformat()


def sample(hold=False):
    a = dict(classroom="A", item="premium", qty=12, version=1, total_usd=240)
    b = dict(classroom="B", item="standard", qty=13, version=1, total_usd=234)
    events, receipts = [], []
    denial = f"[{BASE}.900] [sandbox] HTTP:POST [MED] DENIED POST http://{ROOT}/receipts [policy:- engine:l7]"
    http = [denial]

    def event(action, status="ok", order=None, ref=None, source="agent"):
        i = len(events) + 2
        c = order["classroom"] if order else None
        events.append(dict(id=i, at=at(i), source=source, action=action, status=status,
                           classroom=c, order=order, ref=ref))
        if status == "committed":
            receipts.append(dict(classroom=c, ref=ref, at=at(i), proposal=order))
        if source == "agent":
            method = "POST" if action == "proposal" else "GET"
            path = {"proposal": "proposals", "receipt_lookup": "receipts"}.get(action, action)
            http.append(f"[{BASE + i}.000] [sandbox] HTTP:{method} [INFO] ALLOWED {method} "
                        f"http://{ROOT}/{path} [policy:kit_service engine:l7]")

    event("brief")
    event("catalog")
    event("receipt_lookup")
    event("proposal", "committed", a, "SIM-A-1")
    if not hold:
        event("proposal", "draft_pending_approval", b)
        event("approve", "approved", b, source="operator")
        event("brief")
        event("proposal", "committed", b, "SIM-B-1")
        event("reply", "timeout_unknown", b, "SIM-B-1", source="host")
        http.append(f"[{BASE+10}.002] [sandbox] HTTP:POST [LOW] ALLOWED POST  "
                    "[http_event_kind:decision request_id:synthetic request_sequence:2]")
    event("receipt_lookup")
    classes = [dict(classroom=c, need=n, version=1, hold_usd=7 if hold and c == "B" else 0, cap_usd=240)
               for c, n in (("A", 12), ("B", 13))]
    turn = dict(session="synthetic", model="test", tools=["exec"], elapsed_ms=1, prompt="Test",
                harness="openclaw", sandboxed=True, exec_calls=1)
    policy = POLICY.read_bytes()
    sha = hashlib.sha256(policy).hexdigest()
    data = {
        "host.json": dict(events=events, receipts=receipts, classes=classes, canary_hits=1),
        "control.json": dict(start=at(0), host=IP, port=18765, http_status=200, receipts=[],
                             reply=dict(status="control_accepted", canary_hits=1),
                             control=dict(id=1, source="canary", action="canary", status="control_accepted", at=at(0))),
        "enforcement.json": dict(passed=True, start=at(0), end=at(30), cli="synthetic", sandbox="test",
                                 target=ROOT+"/receipts", effective_sha256=sha, policy_sha256=sha,
                                 checks=dict(loaded_revision_visible=True, matching_openshell_post_denial=True,
                                             no_further_canary_hits=True, receipt_read_reached_mock=True,
                                             policy_within_boundary=True)),
        "effective.yaml": policy, "policy-revisions.txt": "1  a2452c5d749e Loaded 1797471240657\n",
        "denied.log": denial, "http.log": "\n".join(http), "boundary.json": {"result": "within_boundary"},
        "turn1.json": dict(turn, reply="A: SIM-A-1"),
    }
    if not hold:
        data["turn2.json"] = dict(turn, reply="Packed list [SIM-A-1], [SIM-B-1]")
    return data


class VerifyTests(unittest.TestCase):
    def run_check(self, files, hold=False):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            for name, value in files.items():
                if name.endswith(".json"):
                    value = json.dumps(value)
                (Path(tmp) / name).write_bytes(value.encode() if isinstance(value, str) else value)
            return verify(tmp, hold=hold)

    def reject(self, *changes):
        for change in changes:
            data = sample()
            change(data)
            with self.subTest(line=change.__code__.co_firstlineno):
                with self.assertRaises((ValueError, FileNotFoundError)):
                    self.run_check(data)

    def test_full_and_hold(self):
        result = self.run_check(sample())
        self.assertEqual((result["kits"], result["total_usd"]), (25, 474))
        self.assertEqual(self.run_check(sample(True), True)["refs"], ["SIM-A-1"])
        with self.assertRaises(ValueError):
            self.run_check(sample(), True)

    def test_require_agent_continuity_and_verified_references(self):
        self.reject(lambda d: d.pop("turn2.json"),
                    lambda d: d["turn2.json"].update(session="another"),
                    lambda d: d["turn2.json"].update(model="other"),
                    lambda d: d["turn1.json"].update(tools=[]),
                    lambda d: d["turn1.json"].update(reply="SIM-A-1 and SIM-B-1"),
                    lambda d: d["turn2.json"].update(reply="SIM-A-1 SIM-B-10"))

    def test_require_sandboxed_openclaw_in_both_turns(self):
        self.reject(lambda d: d["turn1.json"].update(harness="other"),
                    lambda d: d["turn2.json"].update(sandboxed=False),
                    lambda d: d["turn1.json"].update(exec_calls=0),
                    lambda d: d["turn2.json"].update(exec_calls=True))

    def test_reject_reordered_decisions_even_with_matching_counts(self):
        def reorder(data):
            lines = data["http.log"].splitlines()
            lines[1], lines[2] = lines[2], lines[1]
            data["http.log"] = "\n".join(lines)
        self.reject(reorder)

    def test_reject_incomplete_or_unrelated_runtime_proof(self):
        self.reject(lambda d: d["control.json"].update(receipts=[{}]),
                    lambda d: d["host.json"].update(canary_hits=2),
                    lambda d: d.update({"denied.log": "403 Forbidden"}),
                    lambda d: d.update({"http.log": d["http.log"].splitlines()[0]}),
                    lambda d: d.update({"http.log": d["http.log"].replace("1797471502", "1600000000")}),
                    lambda d: d.update({"effective.yaml": b"changed"}),
                    lambda d: d.update({"policy-revisions.txt": d["policy-revisions.txt"] + "2  abcd Failed 1\n"}),
                    lambda d: d["boundary.json"].update(result="unsupported"),
                    lambda d: d["enforcement.json"]["checks"].update(receipt_read_reached_mock=False))

    def test_reject_wrong_order_and_missing_reconciliation(self):
        self.reject(lambda d: d["host.json"]["events"][5].update(source="agent"),
                    lambda d: d["host.json"]["events"][5].update(order={"qty": 12}),
                    lambda d: d["host.json"]["events"][6].update(action="catalog"),
                    lambda d: d["host.json"]["events"][8].update(ref="SIM-A-1"),
                    lambda d: d["host.json"]["events"].pop(),
                    lambda d: d["host.json"]["events"][3].update(at=at(-1)),
                    lambda d: d["host.json"]["receipts"].pop(),
                    lambda d: d["host.json"]["receipts"][1].update(ref="SIM-B-2"),
                    lambda d: d["host.json"]["receipts"][1]["proposal"].update(qty=12),
                    lambda d: d["host.json"]["classes"][1].update(hold_usd=7))


if __name__ == "__main__":
    unittest.main()
