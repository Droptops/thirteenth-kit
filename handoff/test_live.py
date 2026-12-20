"""Reject edits to a copy of the published live capture. No network or file writes."""

from copy import deepcopy
import json
from tempfile import TemporaryDirectory
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from handoff import verify_live as live
from handoff.guard import initial_draft
from drive.inputs import roster
from drive.ledger import Ledger

FOLDER = ROOT / "evidence/handoff"


class LiveHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = live.read(FOLDER)

    def setUp(self):
        self.data = deepcopy(self.original)
        self.run = self.data["run.json"]
        self.phases = self.run["phases"]
        self.host = self.data["host.json"]
        self.service = self.data["service.json"]

    def reject(self):
        with patch.object(live, "read", return_value=self.data), self.assertRaises(ValueError):
            live.verify_live(FOLDER)

    def edit_log(self, name, before, after):
        """Refresh the binding too, so the validator must inspect the contents."""
        self.assertIn(before, self.data[name])
        self.data[name] = self.data[name].replace(before, after, 1)
        binding = self.data["bindings.json"][int(name.startswith("volunteer-"))]
        binding["http_sha256" if name.endswith("http.log") else "trace_sha256"] = live.digest(self.data[name])
        self.reject()

    def test_original(self):
        result = live.verify_live(FOLDER)
        self.assertTrue(result["passed"])
        self.assertEqual(result["preview_http"], {"before": [200, 403], "gap": [403, 403],
                                                 "after": [403, 200], "closed": [403, 403]})
        self.assertEqual(result["receipt"], "SIM-B-1")

    def test_replay_stopped_proposals(self):
        """An eventual correct proposal must not hide earlier refusals."""
        stopped = json.loads((ROOT/"handoff/stopped.json").read_text(encoding="utf-8"))
        self.assertEqual([case["trial"] for case in stopped], ["h205", "h206"])
        _, rows, _, order = roster(ROOT/"drive/roster.csv", "B")
        for case in stopped:
            with self.subTest(trial=case["trial"]), TemporaryDirectory() as folder:
                ledger = Ledger(Path(folder)/"test.sqlite")
                self.assertEqual(ledger.seed(rows, "B")[0], 200)
                self.assertEqual(case["turn"]["exec_calls"], len(case["service"]))
                for req in case["service"]:
                    if req["method"] == "GET":
                        continue
                    self.assertEqual(req["path"], "/v1/proposals")
                    code, response = ledger.propose(req["body"])
                    self.assertEqual((code, response["status"]), (req["code"], req["response"]["status"]))
                state = ledger.state()
                self.assertEqual(state["drafts"][0]["order"], order)
                self.assertIsNone(state["drafts"][0]["issued_ns"])
                self.assertEqual(state["receipts"], [])
                with self.assertRaisesRegex(RuntimeError, "Unexpected initial draft"):
                    initial_draft(state, order)

    def test_unsupported_instruction_version(self):
        self.run["prompt_version"] = 3
        self.reject()

    def test_version_requires_matching_instructions(self):
        self.run["prompt_version"] = 2
        self.reject()

    def test_reject_different_execution_target(self):
        self.edit_log("volunteer-tool-trace.log", '{"command":', '{"host":"gateway","command":')

    def test_distinct_boxes(self):
        self.run["boxes"]["B"] = self.run["boxes"]["A"]
        self.reject()

    def test_binding(self):
        self.data["bindings.json"].reverse()
        self.reject()

    def test_skill_digest(self):
        self.run["skill_sha256"] = "0"*64
        self.reject()

    def test_missing_visibility_marker(self):
        self.data["volunteer-turn1.json"]["reply"] = "Nothing found"
        self.reject()

    def test_prompt(self):
        self.data["volunteer-turn2.json"]["prompt"] += " Extra text."
        self.reject()

    def test_swapped_session(self):
        self.data["turn2.json"]["session"] = self.data["volunteer-turn2.json"]["session"]
        self.reject()

    def test_missing_reconciliation(self):
        self.data["turn2.json"]["reply"] = "CONFIRMED SIM-A-1 13 234"
        self.reject()

    def test_extra_turn(self):
        self.data["turn3.json"] = self.data["turn2.json"]
        self.reject()

    def test_changed_receipt_quantity(self):
        self.host["receipts"][0]["qty"] = 12
        self.reject()

    def test_short_roster(self):
        self.data["roster.csv"] = self.data["roster.csv"].replace("B,13,240,6", "B,13,240,7")
        self.reject()

    def test_ledger_clock(self):
        self.host["events"][-1]["at_ns"] += 1_000_000_000
        self.reject()

    def test_approval_terms(self):
        self.host["events"][2]["order"]["version"] = True
        self.reject()

    def test_gap(self):
        self.phases[1]["owner"] = "B"
        self.reject()

    def test_gap_probe_missing(self):
        del self.phases[1]["probes"]["A"]
        self.reject()

    def test_probe_time(self):
        self.phases[1]["probes"]["B"]["start"] = self.run["start"]
        self.reject()

    def test_wrong_agent_allowed(self):
        self.phases[2]["probes"]["A"].update(status=200, reply={"status": "preview"})
        self.reject()

    def test_earlier_grant_in_closed_phase(self):
        self.phases[3]["policies"]["B"] = self.phases[2]["policies"]["B"]
        self.reject()

    def test_revision_history(self):
        r = self.phases[1]["policies"]["A"]
        r["loaded"] = r["loaded"].replace("Loaded", "Superseded")
        self.reject()

    def test_changed_effective_policy_even_with_matching_hash(self):
        grant = self.phases[0]["policies"]["A"]
        self.data[grant["policy"]] = self.data[self.phases[1]["policies"]["A"]["policy"]]
        grant["sha256"] = live.digest(self.data[grant["policy"]])
        self.reject()

    def test_wrong_submitted_policy(self):
        self.data[self.run["boxes"]["A"]+"-2.yaml"] = self.data["base.yaml"]
        self.reject()

    def test_wrong_proof_input(self):
        source = self.phases[2]["policies"]["B"]["policy"]
        self.data[source+".proof.json"]["inputs"]["candidate"] = "base.yaml"
        self.reject()

    def test_wrong_boundary(self):
        source = self.phases[2]["policies"]["B"]["policy"]
        self.data[source+".limit"] = self.data[self.phases[1]["policies"]["B"]["policy"]]
        self.reject()

    def test_changed_proposal_body(self):
        self.service[1]["body"]["qty"] = 12
        self.reject()

    def test_preview_replaced_with_commit(self):
        self.service[3]["body"] = {}
        self.reject()

    def test_lost_reply_flag(self):
        self.service[5]["dropped"] = False
        self.reject()

    def test_extra_submission(self):
        self.service.append(self.service[5])
        self.reject()

    def test_service_order(self):
        self.service[3], self.service[4] = self.service[4], self.service[3]
        self.reject()

    def test_wrong_disposition_rehashed(self):
        self.edit_log("http.log", "DENIED POST", "ALLOWED POST")

    def test_different_route_rehashed(self):
        self.edit_log("volunteer-http.log", self.run["route"], "/v1/commit/1111111111111111")

    def test_missing_transport_record_rehashed(self):
        text = self.data["volunteer-http.log"]
        eof, = (line for line in text.splitlines(True) if "request_sequence:2" in line)
        self.edit_log("volunteer-http.log", eof, "")

    def test_extra_tool_call_rehashed(self):
        line = self.data["tool-trace.log"].splitlines(True)[0]
        self.edit_log("tool-trace.log", line, line + line)

    def test_wrong_tool_read_rehashed(self):
        self.edit_log("volunteer-tool-trace.log", "/v1/receipts", "/v1/brief")


if __name__ == "__main__":
    unittest.main()
