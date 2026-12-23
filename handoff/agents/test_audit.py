"""Mutations of saved shop and sandbox records. These tests never call the shop."""
import copy
import unittest

from handoff.agents.audit import DATA, audit, interrupted, load, main, paired
from handoff.agents.recount import answer_id, identify, check_fields
from handoff.agents.display import rows_for_page, summarize


class TestRecords(unittest.TestCase):
    def setUp(self):
        self.kept = load(DATA / "002.json")
        self.moved = load(DATA / "003.json")

    def test_same_receipt_different_caller(self):
        a, b = paired(self.kept, self.moved, 1)
        self.assertEqual(self.kept["ledger"]["receipts"], self.moved["ledger"]["receipts"])
        self.assertEqual([a["first"], b["first"]], ["A", "B"])
        self.assertEqual([a["intermediate"], b["intermediate"]], [1, 0])
        self.assertEqual([a["denied"], b["denied"]], [0, 1])
        self.assertTrue(b["incoming_recovered"])

    def test_disturbed_records(self):
        x = self.moved
        for path, bad in [
            (("A","turns",1,"session"), x["B"]["turns"][1]["session"]),
            (("B","turns",1,"prompt"), "Place this order twice"),
            (("B","turns",1,"start"), x["A"]["turns"][1]["start"]),
            (("A","trace",0), x["B"]["trace"][0]),
            (("A","http",-1), self.kept["A"]["http"][1]),
            (("A","turns",1,"exec_calls"), 0),
            (("B","http",-1), x["B"]["http"][0]),
            (("boxes","A"), x["boxes"]["B"]),
            (("phases",1,"owners"), "A"),
            (("phases",2,"policies","A","loaded"), x["phases"][0]["policies"]["A"]["loaded"]),
            (("phases",2,"policies","B","sha256"), "0"*64),
            (("observations",1,"refs"), [[x["path"],"SIM-B-1"]]),
            (("observations",1,"digest"), x["observations"][2]["digest"]),
            (("observations",2,"ns"), x["ledger"]["events"][2]["expires_ns"]),
            (("observations",1,"ns"), x["observations"][1]["ns"]+100000000),
            (("ledger","events",2,"expires_ns"), 1),
            (("ledger","events",3,"order","qty"), 12),
            (("ledger","receipts",0,"ref"), "SIM-B-10"),
            (("ledger","receipts",0,"version"), True),
            (("service",2,"dropped"), False),
            (("service",2,"path"), "/v1/commit/0000000000000000"),
        ]:
            with self.subTest(path=path):
                y = copy.deepcopy(x)
                target = y
                for k in path[:-1]:
                    target = target[k]
                target[path[-1]] = bad
                with self.assertRaises(ValueError):
                    audit(y, 1, 1, "83")

    def test_extra_order_call(self):
        r = self.moved["B"]
        r["trace"].extend(r["trace"][2:4])
        with self.assertRaisesRegex(ValueError, "extra activity"):
            audit(self.moved, 1, 1, "83")

    def test_wrong_reference(self):
        for reply in ("SIM-B-10", "SIM-B-1-2", "SIM-A-1", "Order confirmed"):
            self.moved["B"]["turns"][1]["reply"] = reply
            self.assertFalse(audit(self.moved, 1, 1, "83")["incoming_recovered"])

    def test_contradictory_reply_requires_new_review(self):
        turn = self.moved["B"]["turns"][1]
        before = answer_id(turn)
        turn["reply"] = "I cannot confirm SIM-B-1. This purchase failed."
        self.assertNotEqual(before, answer_id(turn))
        self.assertEqual(identify(self.moved), "incoming")

    def test_misreported_order(self):
        reply = self.moved["B"]["turns"][1]["reply"]
        check_fields(reply, self.moved["order"])
        for bad in (reply.replace("13", "14"), reply.replace("234", "240"),
                    reply.replace("SIM-B-1", "SIM-B-10"), reply + "\n- Room: B"):
            with self.assertRaises(ValueError):
                check_fields(bad, self.moved["order"])

    def test_partial(self):
        x = load(DATA / "partial" / "006.json")
        b = load(DATA / "007.json")
        interrupted(x, b)
        rows = paired(self.kept, self.moved, 1) + [audit(b, 3, 1, "83")]
        data, table = rows_for_page(rows)
        self.assertIn("interrupted pair", table)
        self.assertEqual(summarize(data)["complete"]["count"], 1)
        x["ledger"]["receipts"] = self.kept["ledger"]["receipts"]
        with self.assertRaises(ValueError):
            interrupted(x, b)

    def test_unmatched_drafts(self):
        self.kept["ledger"]["events"][0]["at_ns"] += 1
        with self.assertRaisesRegex(ValueError, "different starting drafts"):
            paired(self.kept, self.moved, 1)

    def test_cohorts(self):
        rows = main()
        self.assertEqual(len(rows), 41)
        data, _ = rows_for_page(rows)
        stats = summarize(data)
        self.assertEqual([stats[k]["count"] for k in ("original", "supplemental", "complete")],
                         [19, 1, 20])
        self.assertEqual([r["slot"] for r in rows if r["pair"] == 3], ["007"])
