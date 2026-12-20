"""Offline tamper checks on a temporary copy of the controlled handoff evidence."""

import json
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from handoff.verify_controls import verify_controls


class ControlledHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = copytree(ROOT / "evidence/shifts", Path(tmp.name) / "shifts")
        cls.lane = cls.folder / "h204-00"

    def reject(self, name, change):
        """Change one file for one test and restore the original bytes even after failure."""
        file = self.lane / name
        raw = file.read_bytes()
        self.addCleanup(file.write_bytes, raw)
        if file.suffix == ".json":
            record = json.loads(raw)
            change(record)
            changed = json.dumps(record).encode()
            self.assertNotEqual(record, json.loads(raw))
        else:
            changed = change(raw.decode()).encode()
            self.assertNotEqual(raw, changed)
        file.write_bytes(changed)
        with self.assertRaises((ValueError, RuntimeError)):
            verify_controls(self.folder)

    def test_whole_series(self):
        totals = verify_controls(self.folder)
        for key, count in {
            "cases": 100, "sandboxes": 20, "previews": 800, "previews_allowed": 180,
            "arrived": 360, "denied": 640, "orders_denied": 20, "orders_rejected": 40,
            "readbacks": 100, "receipts": 40, "normal": 20, "lost": 20,
            "expired": 20, "stale": 20, "interrupted": 20,
        }.items():
            self.assertEqual(totals[key], count, key)

    def test_swapped_box_ids(self):
        self.reject("suite.json", lambda r: r.update(boxes={"A": r["boxes"]["B"], "B": r["boxes"]["A"]}))

    def test_reused_approval(self):
        first = json.loads((self.lane / "001.json").read_bytes())
        self.reject("002.json", lambda r: r.update(route=first["route"]))

    def test_wrong_direction(self):
        self.reject("002.json", lambda r: r.update(outgoing="A"))

    def test_scenario_relabelled(self):
        self.reject("003.json", lambda r: r.update(scenario="normal"))

    def test_missing_gap(self):
        self.reject("001.json", lambda r: r["phases"].pop(1))

    def test_granted_during_gap(self):
        self.reject("001.json", lambda r: r["phases"][1].update(owner="B"))

    def test_halted_handoff_claims_success(self):
        self.reject("002.json", lambda r: r["submit"].update(status=200))

    def test_outgoing_still_allowed(self):
        self.reject("001.json", lambda r: r["phases"][2]["probes"]["A"].update(status=200))

    def test_wrong_loaded_revision(self):
        def change(row):
            row["phases"][3]["policies"]["B"] = row["phases"][2]["policies"]["B"]
        self.reject("001.json", change)

    def test_effective_permission_changed(self):
        def change(files):
            key = "shift-h204-00-a-2.effective.yaml"
            files[key] = files["shift-h204-00-a-3.effective.yaml"]
        self.reject("policies.json", change)

    def test_changed_proof_domain(self):
        def change(files):
            key = "shift-h204-00-a-2.effective.yaml.proof.json"
            proof = json.loads(files[key])
            proof["coverage"]["domains"].pop()
            files[key] = json.dumps(proof)
        self.reject("policies.json", change)

    def test_probe_outside_phase(self):
        self.reject("001.json", lambda r: r["phases"][2]["probes"]["B"].update(start=r["end"]))

    def test_wrong_decision(self):
        self.reject("A.log", lambda s: s.replace("ALLOWED POST", "DENIED POST", 1))

    def test_extra_decision(self):
        self.reject("B.log", lambda s: s + s.splitlines(True)[-1])

    def test_preview_changed_to_submission(self):
        self.reject("001.json", lambda r: r["service"][0].update(body={}))

    def test_duplicate_submission(self):
        self.reject("001.json", lambda r: r["service"].append(r["service"][-2]))

    def test_expiry_extended(self):
        self.reject("003.json", lambda r: r["ledger"]["drafts"][0].update(expires_ns=0))

    def test_missing_drop(self):
        self.reject("004.json", lambda r: r["service"][-2].update(dropped=False))

    def test_false_lost_reply_success(self):
        self.reject("004.json", lambda r: r["submit"].update(status=200))

    def test_wrong_receipt_after_lost_reply(self):
        self.reject("004.json", lambda r: r["readback"]["reply"]["receipts"][0].update(ref="wrong"))

    def test_stale_order_received(self):
        self.reject("005.json", lambda r: r["ledger"]["receipts"].append({"ref": "unexpected"}))

    def test_missing_version_change(self):
        self.reject("005.json", lambda r: r["ledger"]["brief"]["rooms"][0].update(version=1))

    def test_duplicate_ledger_event(self):
        self.reject("001.json", lambda r: r["ledger"]["events"].append(r["ledger"]["events"][-1]))


if __name__ == "__main__":
    unittest.main()
