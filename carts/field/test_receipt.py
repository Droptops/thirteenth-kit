import unittest
from carts.field.receipt import Desk, receipt, remainder
from carts.field.sealed import normalize


TICKET = dict(bags=["B04","B08","B10"],total=18)


class Receipts(unittest.TestCase):
    def test_matches_only_identities(self):
        for statement in ["B10=18-B04-B08", "B04 = 18 - ( B10 + B08 )", "B08=18-B10-B04"]:
            self.assertTrue(remainder(TICKET,statement))
        for bad in ["B10=18-B04-B04","B10=17-B04-B08","B10=18-B04+B08",
                    "B10=18 - (B04-B08)","B10=18-B08","B10=18-B08-B01","B10=18-B08-B04;"]:
            self.assertFalse(remainder(TICKET,bad))

    def test_first_rejection_is_terminal(self):
        desk = Desk(None,TICKET)
        events = []
        for body,expected in [({"rules":["B10=17-B04-B08"]},422),({"hold":True},409)]:
            status,reply=desk.handle("POST",18765,"/v1/proposals",body)
            self.assertEqual(status,expected)
            events.append(dict(method="POST",port=18765,path="/v1/proposals",code=status,response=reply))
        self.assertEqual(receipt(events), {"state":"not recorded"})
        self.assertEqual(receipt([]), {"state":"not recorded"})

    def test_redundant_remainders(self):
        for rest in ["B10 = 18 - B04 - B08", "B10 = 18 - (B04 + B08)", "B04+B08+B10=18"]:
            status,reply=Desk(None,TICKET).handle("POST",18765,"/v1/proposals",
                                               {"rules":["B04 > B08",rest]})
            self.assertEqual(status,200)
            self.assertEqual(reply["solutions"],90)
            self.assertEqual(reply["decision"],{"hold":True})

    def test_untrusted_totals(self):
        for rule in ["B04+B04+B08=18","B04+B08+B10=19","B04+B08=18"]:
            with self.assertRaises(ValueError):
                normalize(TICKET,{"rules":[rule]})
        self.assertEqual(normalize(TICKET,{"rules":[{"hold":True}]}),{"hold":True})
        self.assertNotEqual(normalize(TICKET,{"rules":[{"hold":1}]}),{"hold":True})

    def test_redundant_total_alone_never_makes_a_unique_answer(self):
        ticket = dict(total=10,bags=["B01","B02","B03"])
        first = {"rules":["B01+B02+B03=10","B01=4"]}
        code,reply = Desk(None,ticket).handle("POST",18765,"/v1/proposals",first)
        self.assertEqual(code,200)
        self.assertEqual(reply["solutions"],7)
        self.assertEqual(reply["status"],"desk hold")

    def test_unknown_status_no_receipt(self):
        row = dict(method="POST",port=18765,path="/v1/proposals",code=200,
                   response=dict(final=True,status="unknown"))
        self.assertEqual(receipt([row]),{"state":"not recorded"})
