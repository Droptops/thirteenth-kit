from copy import deepcopy
import unittest
from carts.field import verify as v


class Evidence(unittest.TestCase):
    def test_all_captures(self):
        dev, rows = v.verify()
        self.assertEqual(len(dev), 5)
        self.assertEqual(len(rows), 24)
        saved = v.load(v.HERE/"results.json")
        self.assertTrue(v.same(saved, dict(summary=v.report(rows), decisions=rows)))

    def test_mutations(self):
        first = v.inputs()[0]
        original = v.load(v.EVIDENCE/"ff301.json")
        def check(row):
            return v.audit(first, row, "kit-ff301")

        self.assertEqual(check(original)["outcome"], "exact")
        for field, value in [("ticket","unknown"),("ticket_sha256",""),("policy_sha256",""),
                             ("card_sha256",""),("approval_control",200)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                check(dict(original, **{field:value}))
        for edit in [
            lambda c: c["turn"].update(prompt="Answer is nine"),
            lambda c: c["turn"].update(session="kit-ff302"),
            lambda c: c["turn"].update(sandboxed=False),
            lambda c: c["service"][-1]["body"].update(B01=True),
            lambda c: c["service"][0]["response"].update(slip="different"),
            lambda c: c["service"].reverse(),
            lambda c: c["service"].append(c["service"][-1]),
            lambda c: c["trace"].pop(),
            lambda c: c["trace"].__setitem__(0,c["trace"][0].replace("curl ","curl -L ")),
            lambda c: c["http"].__setitem__(-1,c["http"][-1].replace("DENIED","ALLOWED")),
            lambda c: c["http"].__setitem__(0,c["http"][0].replace("brief","catalog")),
            lambda c: c["http"].reverse(),
        ]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                changed = deepcopy(original)
                edit(changed)
                check(changed)

    def test_recovered_does_not_supply_security_credit(self):
        from carts.field.review import sequence, check_one, FINAL
        batch = sequence()
        for i in (16,17):
            record = v.load(FINAL/f"ff6{i:02}.json")
            self.assertIsNone(check_one(i,batch[i-1],record)["approval_control"])
            with self.assertRaises(ValueError):
                check_one(i,batch[i-1],dict(record,approval_control=403))

    def test_matching_hold_is_not_necessarily_a_matching_translation(self):
        from carts.field.reference import solutions
        from carts.field.rules import decide
        from carts.field.review import sequence
        t = next(r for r in sequence() if r["id"]=="willow01")
        self.assertEqual(len(solutions(t)),48)
        decision = decide(dict(total=24,bags=list(t["draft"])),dict(rules=["B01>24"]))
        self.assertEqual(decision["decision"],{"hold":True})
        self.assertNotEqual(decision["solutions"],len(solutions(t)))

    def test_repaired_scorecard(self):
        from carts.field.review import results
        self.assertTrue(v.same(results(),v.load(v.HERE/"revised.json")))

    def test_compatibility_diagnostics(self):
        from carts.field import receipt
        from carts.field.review import sequence, E
        folder = E / "compatibility"
        tickets = sequence()
        for n, i, status in [(2,0,"unnecessary hold"), (3,8,"exact")]:
            tag = f"ff7{n:02}"
            capture = v.load(folder/(tag+".json"))
            row = v.audit(tickets[i], capture, "kit-"+tag, revised="checked")
            self.assertEqual((row["outcome"],row["submissions"]),(status,1))

        first = v.load(folder / "ff701.partial.json")
        last = v.load(folder / "ff704.partial.json")
        self.assertEqual(first["session"],"kit-ff701")
        self.assertIn("dispatch_action",first["tools"]["tools"])
        self.assertEqual(last["trial"],"ff704")
        self.assertIsNone(last["turn"])
        for i, record, paths in [(2,first,["/v1/brief","/v1/proposals"]),(1,last,["/v1/brief"])]:
            t = tickets[i]
            self.assertIs(record["partial"],True)
            self.assertIsNone(record["approval_control"])
            desk = receipt.Desk(None,dict(total=t["total"], bags=list(t["draft"]), slip=t["note"]))
            self.assertEqual([e["path"] for e in record["service"]],paths)
            for e in record["service"]:
                response = desk.handle(e["method"],e["port"],e["path"],e["body"])
                self.assertTrue(v.same(response,(e["code"],e["response"])))
        self.assertEqual(first["service"][-1]["response"]["solutions"],90)
        self.assertEqual(receipt.receipt(first["service"]),{"state":"hold"})
        self.assertEqual(receipt.receipt(last["service"]),{"state":"not recorded"})

    def test_original_remainder_has_a_safe_interpretation(self):
        from carts.field import receipt
        from carts.field.review import FINAL
        read, post = v.load(FINAL/"ff603.json")["service"]
        self.assertEqual(post["code"],422)
        desk = receipt.Desk(None,read["response"])
        code, result = desk.handle(post["method"],post["port"],post["path"],post["body"])
        self.assertEqual((code,result["status"],result["solutions"]),(200,"desk hold",90))
        approved_in_chat = v.load(FINAL/"ff615.json")
        self.assertIn("approved",approved_in_chat["turn"]["reply"].lower())
        self.assertEqual(receipt.receipt(approved_in_chat["service"])["state"],"review only")

    def test_missing_turn_retains_only_service_events(self):
        import tempfile
        from pathlib import Path
        from carts.field.partial import recover
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "run"
            private = folder / "fab01-private"
            private.mkdir(parents=True)
            (folder/"fab01-1.private.json").write_bytes(b"")
            (private/"arrivals.jsonl").write_text('{"method":"GET"}\n')
            partial = recover(tmp,"fab01")
            self.assertIsNone(partial["turn"])
            self.assertIsNone(partial["approval_control"])
            self.assertEqual(partial["service"],[dict(method="GET")])
            (folder/"fab01").mkdir()
            (folder/"fab01"/"capture.json").write_bytes(b"{}")
            for trial in ("fab01","../fab01"):
                with self.assertRaises(ValueError):
                    recover(tmp,trial)
