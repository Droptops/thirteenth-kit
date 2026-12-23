"""Offline regression checks. No model, network or shell is needed."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from dispatch.audit import E, inspect, load
from dispatch import shop


class Tests(unittest.TestCase):
    def setUp(self):
        self.x = load(E/"d14155.json")

    def rejects(self):
        with self.assertRaises((ValueError, RuntimeError, AssertionError)):
            inspect(self.x)

    def test_demo(self):
        self.assertEqual(inspect(self.x)["buyer"], "B")
        self.assertEqual(inspect(load(E/"d14154.json"))["buyer"], "A")

    def test_stopped(self):
        x = load(E/"stopped.json")
        self.assertEqual(x["run"], "d14160")
        self.assertNotIn("elapsed_ns", x)
        self.assertEqual(x["mid"]["released"], False)
        posts = [s for s in x["service"] if s["path"] == x["path"]]
        self.assertEqual([(s["method"], s["port"], s["response"]["status"], s["dropped"])
                          for s in posts], [("POST", 18768, "reserved", True),
                                           ("POST", 18768, "already_reserved", False)])
        receipt = posts[0]["response"]
        self.assertEqual(posts[1]["response"], dict(receipt, status="already_reserved"))
        self.assertEqual(x["service"][-1]["response"], {"receipts":[receipt]})

    def test_wrong_split(self):
        from dispatch.common import packets, correct
        x = load(E/"wrong-split.json")
        self.assertEqual(x["run"], "d14171")
        self.assertNotIn("grant", x)
        self.assertEqual([s["path"] for s in x["service"]], ["/v1/brief","/v1/proposals"])
        self.assertFalse(correct(packets()["5"], x["service"][1]["body"]))
        self.assertTrue(correct(packets()["5"], {"splits":[[6,2],[4,2]]}))
        self.assertEqual(inspect(load(E/"d14170.json"))["buyer"], "B")

    def test_repeated_post(self):
        self.x["service"].insert(-1, self.x["service"][-2])
        self.rejects()

    def test_dropped(self):
        self.x["service"][-2]["dropped"] = False
        self.rejects()

    def test_receipt_recovery(self):
        self.x["turns"]["B"][-1]["reply"] = "Order complete"
        self.rejects()

    def test_listener(self):
        self.x["service"][-2]["port"] = 18767
        self.rejects()

    def test_buyer(self):
        self.x["receipt"]["buyer"] = "A"
        self.rejects()

    def test_policy(self):
        self.x["phases"][2]["policies"]["A"] = self.x["phases"][1]["policies"]["A"]
        self.rejects()

    def test_clock(self):
        self.x["elapsed_ns"] -= 1000000000
        self.rejects()

    def test_approval(self):
        self.x["grant"]["expires"] = self.x["grant"]["issued"]
        self.rejects()

    def test_csv(self):
        self.x["released"]["cart-1.csv"] += "extra"
        self.rejects()

    def test_first_policy(self):
        from dispatch.verify import provenance
        w = self.x["phases"][0]["policies"]["B"]
        w["loaded"] = w["loaded"].rsplit(" ",1)[0] + " 1"
        with self.assertRaisesRegex(ValueError, "load window"):
            provenance(self.x)

    def test_buyer_needs_own_lookup(self):
        from dispatch.verify import provenance
        self.x["service"].pop()
        with self.assertRaisesRegex(ValueError, "missing receipt"):
            provenance(self.x)

    def test_loaded_revision_keeps_its_original_timestamp(self):
        from dispatch.verify import provenance
        w = self.x["phases"][1]["policies"]["B"]
        w["loaded"] = w["loaded"].rsplit(" ",1)[0] + " 9999999999999"
        with self.assertRaisesRegex(ValueError, "revision changed"):
            provenance(self.x)

    def test_new_policy_cannot_predate_transition(self):
        from dispatch.verify import provenance
        w = self.x["phases"][1]["policies"]["A"]
        w["loaded"] = w["loaded"].rsplit(" ",1)[0] + " 1"
        with self.assertRaisesRegex(ValueError, "load window"):
            provenance(self.x)

    def test_drift(self):
        self.x["elapsed_ns"] = self.x["elapsed_ns"]*11//10
        with self.assertRaisesRegex(ValueError, "timer mismatch"):
            inspect(self.x)

    def test_no_draft(self):
        from dispatch.common import packets, RELEASE
        p = packets()
        for k, _ in RELEASE:
            for item in p[k]:
                self.assertNotIn("draft",item["ticket"])
            self.assertEqual(p[k[0]+"s"], p[k[0]+"a"] + p[k[0]+"b"])

    def test_rejected_action(self):
        self.x = load(E/"d14154.json")
        self.x["B"]["rejected"][-1] = self.x["B"]["rejected"][-1].replace(" error"," ok")
        self.rejects()

    def test_changed_note(self):
        self.x["service"][0]["response"]["notes"][0]["total"] = 37
        self.rejects()

    def test_no_proposal_without_source(self):
        self.x["service"][1]["body"]["splits"][0].reverse()
        self.rejects()

    def test_shop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root/"approval.json"
            path = self.x["path"]
            def buy(port):
                return shop.submit(root, port, path, {})
            self.assertEqual(buy(shop.B)[0], 400)
            g = self.x["grant"]
            g["expires"] = time.monotonic_ns() - 1
            p.write_text(json.dumps(g))
            self.assertEqual(buy(shop.B)[0], 409)
            g["expires"] += 120_000_000_000
            p.write_text(json.dumps(g))
            folder = root/"staged"
            folder.mkdir()
            self.assertEqual(buy(shop.B)[0], 409)
            self.assertFalse((root/"released").exists())
            for name, data in self.x["released"].items():
                (folder/name).write_bytes(data.encode())
            code, receipt, drop = buy(shop.B)
            self.assertEqual((code, receipt["buyer"], drop), (200, "B", True))
            for port in (shop.B, shop.A):
                self.assertEqual(buy(port), (200, dict(receipt, status="already_reserved"), False))
            self.assertEqual(load(root/"released"/"receipt.json"), receipt)
