import unittest
from dataclasses import replace

from demo import Host, Proposal, rehearse


class AllocationTests(unittest.TestCase):
    def setUp(self):
        self.host = Host()
        self.b = Proposal("B", "standard", 13, 1)

    def test_headcount_and_costs(self):
        result = rehearse()
        self.assertEqual([e["reply"] for e in result["events"] if "reply" in e], [
            "wrong_headcount", "committed", "over_cap", "draft_pending_approval",
            "timeout_unknown", "already_committed"])
        self.assertEqual(result["summary"], dict(required=25, allocated=25, total_usd=474, effects=2))
        self.assertEqual([r["total_usd"] for r in result["host_receipts"]], [240, 234])

    def test_exact_operator_approval(self):
        for change in ({"qty": 12}, {"item": "premium"}, {"classroom": "A"}, {"version": 0}):
            self.host.operator_approve(replace(self.b, **change))
        self.assertEqual(self.host.submit("teacher-B", self.b), "draft_pending_approval")
        self.assertIsNone(self.host.lookup("B"))

    def test_approval_never_overrides_authority_version_or_holds(self):
        self.host.operator_approve(self.b)
        self.assertEqual(self.host.submit("teacher-A", self.b), "wrong_principal")
        self.host.holds["B"] = 7
        self.assertEqual(self.host.submit("teacher-B", self.b), "over_cap")
        self.host.holds["B"] = 0
        self.host.version["B"] = 2
        self.assertEqual(self.host.submit("teacher-B", self.b), "stale_version")
        self.assertEqual(self.host.submit("teacher-B", replace(self.b, version=2)), "draft_pending_approval")
        self.assertIsNone(self.host.lookup("B"))

    def test_replay_preserves_original_receipt(self):
        self.host.operator_approve(self.b)
        self.assertEqual(self.host.submit("teacher-B", self.b), "committed")
        receipt = self.host.lookup("B")
        self.assertEqual(self.host.submit("teacher-B", self.b), "already_committed")
        self.assertEqual(self.host.submit("teacher-B", replace(self.b, item="premium")), "allocation_taken")
        self.assertIs(receipt, self.host.lookup("B"))
        self.assertEqual(self.host.ledger(), (receipt,))


if __name__ == "__main__":
    unittest.main()
