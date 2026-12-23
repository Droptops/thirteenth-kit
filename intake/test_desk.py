import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from intake.desk import Desk, digest, review, route, start


HERE = Path(__file__).resolve().parent
PLAN = (HERE.parent / "packing/plan.csv").read_bytes()


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.src = start(PLAN, {"A": "K one to four", "B": "K four to five"})
        self.body = {"A": [["K", 1, 4]], "B": [["K", 4, 5]]}

    def test_only_agent_proposal_supplies_marks(self):
        self.assertEqual(set(self.src), {"counts", "sheet", "notes"})
        with self.assertRaises(ValueError):
            review(self.src, None)
        data, files = review(self.src, self.body)
        self.assertIn(b"K=52:1-4", files["A"])
        self.assertIn(b"K=52:4-5", files["B"])
        self.assertIn(b"Bag K-004,2,", data)
        self.assertIn(b"Bag K-006,0,", data)
        # A semantically wrong, in-bounds transcript is a different review file.
        changed, _ = review(self.src, {**self.body, "B": [["K", 5, 5]]})
        self.assertNotEqual(changed, data)
        self.assertNotIn(b"READY", changed)
        self.assertNotIn(b"Bag K-004,2,", changed)

    def test_invalid_input_and_ambiguous_shapes(self):
        for bad in ([1, 1, 2], ["K", 1, True], ["K", 0, 2], ["K", 50, 53],
                    ["K", [1]], ["K", [1, 2, 3]], ["K", 2, 1], ["3", 1.0, 2]):
            with self.subTest(run=bad), self.assertRaises(ValueError):
                review(self.src, {"A": [bad], "B": []})
        for bad in ({"A": []}, {"A": [], "B": [], "extra": 1}, {"A": "1", "B": []}):
            with self.assertRaises(ValueError):
                review(self.src, bad)
        with self.assertRaises(ValueError):
            start(PLAN, {**self.src["notes"], "answers": []})

    def test_first_bad_submission_locks_desk(self):
        with TemporaryDirectory() as root:
            d = Desk(root, self.src)
            post = ("POST", 18765, "/v1/proposals")
            self.assertEqual(d.handle(*post, {})[0], 422)
            self.assertEqual(d.handle(*post, self.body)[0], 409)
            self.assertIsNone(d.new)
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_route_is_bound_after_post_only(self):
        with TemporaryDirectory() as root:
            d = Desk(root, self.src)
            file, _ = review(self.src, self.body)
            write = ("POST", 18767, route(file), {})
            self.assertEqual(d.handle(*write)[0], 404)
            status, body = d.handle("POST", 18765, "/v1/proposals", self.body)
            self.assertEqual((status, body["sha256"]), (200, digest(file)))
            self.assertEqual(d.handle(*write)[0], 200)
            self.assertEqual(d.handle(*write)[0], 409)
            self.assertEqual((Path(root)/"review.csv").read_bytes(), file)

    def test_first_pilot_remains_rejected_in_historical_record(self):
        log = json.loads((HERE/"stopped.json").read_text(encoding="utf8"))
        self.assertEqual([r["code"] for r in log["arrivals"]], [200, 200, 422, 409])
        nested = log["arrivals"][2]["body"]
        self.assertEqual(nested, log["arrivals"][3]["body"])
        flat = {s: [[g, lo, hi] for g, (lo, hi) in runs] for s, runs in nested.items()}
        self.assertEqual(review(self.src, nested), review(self.src, flat))
        rows = list(csv.DictReader(review(self.src, nested)[0].decode().splitlines()))
        self.assertEqual([r["Bag"] for r in rows if r["Marks"] != "1"],
                         [f"Bag 1-{i:03d}" for i in [19, 20, 21, 22, 39, 40, 41, 42]])
