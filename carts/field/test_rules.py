"""Checks independent of the agent's answers."""
import itertools
import unittest
from carts.field.rules import Desk, decide


class TestRelations(unittest.TestCase):
    def test_cardinality(self):
        for total in range(1,25):
            for k in (2,3):
                bags = ["B01","B02","B03"][:k]
                vectors = [v for v in itertools.product(range(total+1), repeat=k) if sum(v)==total]
                for rule, predicate in [
                    ("B01=B02", lambda x,y,*_:x==y),
                    ("B01 > B02", lambda x,y,*_:x>y),
                    ("B01 = B02 + 2", lambda x,y,*_:x==y+2),
                    ("B01 = B02 * 2", lambda x,y,*_:x==2*y),
                    ("B01 = B02 - 2", lambda x,y,*_:x==y-2),
                    ("B02 = 0", lambda x,y,*_:y==0),
                ]:
                    matches = [v for v in vectors if predicate(*v)]
                    result = decide(dict(total=total,bags=bags),dict(rules=[rule]))
                    self.assertEqual(result["solutions"],len(matches))
                    expected = dict(zip(bags,matches[0])) if len(matches)==1 else {"hold":True}
                    self.assertEqual(result["decision"],expected)

    def test_combined(self):
        ticket = dict(total=30,bags=["B01","B05","B08"])
        self.assertEqual(decide(ticket, dict(rules=["B01=B05", "B08=B01+6"]))["decision"],
                         {"B01":8, "B05":8, "B08":14})
        self.assertEqual(decide(ticket, dict(rules=["B01=B05","B01>B05"]))["solutions"],0)
        self.assertEqual(decide(ticket, {"hold":True})["status"],"clerk hold")

    def test_invalid_locked(self):
        for body in [{"rules":[]},{"rules":["B00=B02"]},{"rules":["B01=1/0"]},{"rules":[False]},
                     {"rules":["B01+B02=11"]},{"hold":1},{"B01":5,"B02":6},{"rules":["B01=5"]*9}]:
            desk=Desk(None,dict(total=11,bags=["B01","B02"]))
            def post(value):
                return desk.handle("POST",18765,"/v1/proposals",value)[0]
            self.assertEqual(post(body),422)
            self.assertEqual(post({"rules":["B01=B02"]}),409)

    def test_two_unsafe_guesses(self):
        for total, bags, relation, count in [(11,["B05","B06"],"B05=B06",0),
                                               (18,["B04","B08","B10"],"B04>B08",90)]:
            result=decide(dict(total=total,bags=bags),dict(rules=[relation]))
            self.assertEqual(result,{"status":"desk hold","solutions":count,"decision":{"hold":True}})
