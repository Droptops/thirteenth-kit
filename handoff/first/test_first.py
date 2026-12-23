import unittest
from copy import deepcopy
from handoff.first.check import check_agents
from handoff.first.verify import E, load, inspect_pair, verify


class Matched(unittest.TestCase):
    def test_all_pairs(self):
        self.assertEqual(verify(),20)

    def test_counterexamples(self):
        original=load(E/"01.json")
        def hashes(x):
            name=next(iter(x["policies"]))
            x["policies"][name]+="changed"
        for change in [
            lambda x:x["arms"][1]["calls"][0].update(sandbox=x["boxes"]["B"]),
            lambda x:x["arms"][1]["calls"][0].update(revision=1),
            lambda x:x["arms"][1]["calls"][0]["witness"].update(arrivals=1),
            lambda x:x["arms"][1]["calls"][1]["witness"].update(digest=""),
            lambda x:x["arms"][1]["service"].pop(0),
            lambda x:x["arms"][0]["calls"][0].update(body_sha256=""),
            lambda x:x["arms"][1]["calls"][1].update(start_ns=1),
            lambda x:x["arms"][1]["phases"].pop(1),
            lambda x:x["arms"][1]["ledger"]["events"][2].update(expires_ns=0),
            lambda x:x["arms"][0]["service"][0].update(dropped=False),
            lambda x:x["arms"][0]["ledger"]["receipts"].append({}),
            lambda x:x["events"]["A"].reverse(),
            lambda x:x["events"].update(A=x["events"]["B"]),
            lambda x:x.update(outgoing="B"),
            lambda x:x["arms"][1]["phases"][2]["policies"]["B"].update(at=x["end"]),
            hashes
        ]:
            x=deepcopy(original)
            change(x)
            with self.subTest(change=change), self.assertRaises((ValueError,RuntimeError,StopIteration)):
                inspect_pair(x,1)

    def test_agent_counterexamples(self):
        original=load(E/"openclaw"/"session.json")
        check_agents(original)
        for change in [
            lambda x:x["A"]["turns"][1].update(prompt="Submit this order"),
            lambda x:x["B"]["turns"][1].update(exec_calls=1),
            lambda x:x["A"]["http"].pop(),
            lambda x:x["B"]["trace"].extend(x["B"]["trace"][2:4]),
            lambda x:x["B"]["http"].pop(2),
            lambda x:x["B"]["turns"][1].update(session="kit-m7421"),
            lambda x:x["observations"][1].update(refs=[["order","SIM-B-1"]]),
            lambda x:x["phases"][1].update(owners="B"),
            lambda x:x["service"][2].update(dropped=False),
            lambda x:x["service"].pop(),
            lambda x:x["ledger"]["receipts"][0].update(qty=12),
            lambda x:x["B"]["turns"][1].update(start=x["A"]["turns"][1]["start"]),
        ]:
            x=deepcopy(original)
            change(x)
            with self.subTest(change=change), self.assertRaises((ValueError,RuntimeError,StopIteration)):
                check_agents(x)
