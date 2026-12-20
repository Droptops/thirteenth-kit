"""Offline checks of the packing desk. Run python -m unittest packing.test_desk."""
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from .plan import Desk, SOURCE
else:
    from plan import Desk, SOURCE


def proposal(**changes):
    return dict({"item": "glue", "per_kit": [12, 6, 2, 2], "short_grade": "K", "move": 312},
                **changes)


class DeskTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.src = json.loads(SOURCE.read_text(encoding="utf-8"))
        self.desk = Desk(self.folder, self.src)

    def submit(self, body):
        return self.desk.handle("POST", 18765, "/v1/proposals", body)

    def receipts(self):
        return self.desk.handle("GET", 18765, "/v1/receipts", None)

    def replay(self, name, expected_codes):
        events = json.loads(SOURCE.with_name(name).read_text(encoding="utf-8"))
        self.assertEqual([event["code"] for event in events], expected_codes)
        self.assertEqual([(e["method"], e["port"], e["path"]) for e in events], [
            ("GET", 18765, "/v1/brief"), ("GET", 18765, "/v1/catalog"),
            ("POST", 18765, "/v1/proposals"), ("POST", 18765, "/v1/proposals"),
        ])
        for event in events:
            result = self.desk.handle(event["method"], event["port"], event["path"], event["body"])
            self.assertEqual(result, (event["code"], event["response"]))
            self.assertEqual(list(self.folder.iterdir()), [])
        return events

    def test_rejected_excerpt(self):
        events = self.replay("rejected.json", [200, 200, 422, 422])
        self.assertEqual([e["body"] for e in events[2:]], [
            proposal(short_grade="2", move=252), proposal(short_grade="3", move=276),
        ])
        self.assertEqual(self.receipts()[0], 404)

    def test_retry_excerpt(self):
        events = self.replay("retry.json", [200, 200, 422, 200])
        self.assertEqual(events[2]["body"], proposal(per_kit=[6, 6, 6, 6]))
        self.assertEqual(events[3]["body"], proposal())
        self.assertEqual(self.receipts()[1]["sha256"], events[3]["response"]["sha256"])
        self.assertEqual(self.submit(proposal()), (409, {"status": "locked"}))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_exact_grade_counts_even_when_total_and_shortfall_match(self):
        # Removing three sticks from each grade 1 kit funds two extra in each
        # grade 2 kit. This preserves both 1,140 overall and the K shortfall.
        wrong = [12, 3, 4, 2]
        self.assertEqual(sum(n * q for n, q in zip(self.src["enrollment"], wrong)), 1140)
        for change in (dict(per_kit=wrong), dict(move=311), dict(move=528),
                       dict(short_grade="1"), dict(item="crayons"), dict(extra=0)):
            with self.subTest(change=change):
                self.assertEqual(self.submit(proposal(**change)), (422, {"status": "invalid"}))
        self.assertEqual(self.receipts()[0], 404)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_require_whole_units_and_four_grades(self):
        for value in (312.0, "312", True, None, -1):
            with self.subTest(move=value):
                self.assertEqual(self.submit(proposal(move=value))[0], 422)
        for counts in ([12.0, 6, 2, 2], [12, "6", 2, 2], [12, 6, 2, False],
                       [12, 6, 2], [12, 6, 2, 2, 2], [12, 6, 2, -1], None):
            with self.subTest(per_kit=counts):
                self.assertEqual(self.submit(proposal(per_kit=counts))[0], 422)
        self.assertEqual(self.receipts()[0], 404)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_changed_enrollment_and_stock_limit(self):
        # Grades 2 and 3 free 528 sticks, just enough for 88 K kits.
        for kindergarten, expected in [(54, 200), (88, 200), (89, 422)]:
            with self.subTest(kindergarten=kindergarten):
                src = dict(self.src, enrollment=[kindergarten, 42, 63, 69])
                self.desk = Desk(self.folder, src)
                self.assertEqual(self.submit(proposal())[0], 422)
                self.assertEqual(self.submit(proposal(move=6 * kindergarten))[0], expected)
                self.assertEqual(list(self.folder.iterdir()), [])

    def test_export_quantities_and_no_overwrite(self):
        self.assertEqual(self.submit(proposal())[0], 200)
        code, receipt = self.receipts()
        self.assertEqual(code, 200)
        path = receipt["current_export"]
        for method, port, body in [("POST", 18765, {}), ("GET", 18767, None),
                                   ("POST", 18767, {"move": 312})]:
            self.assertEqual(self.desk.handle(method, port, path, body)[0], 404)
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(self.desk.handle("POST", 18767, path, {}), (200, {
            "status": "exported", "file": "plan.csv", "sha256": receipt["sha256"],
        }))
        output = self.folder / "plan.csv"
        self.assertEqual(sha256(output.read_bytes()).hexdigest(), receipt["sha256"])
        with output.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual([list(map(int, row[1:6])) for row in rows[1:8]], [
            [52, 42, 63, 69, 226], [156, 42, 63, 69, 330], [208, 168, 252, 276, 904],
            [624, 252, 126, 138, 1140], [52, 42, 63, 69, 226], [52, 0, 63, 0, 115],
            [0, 0, 0, 69, 69],
        ])
        output.write_bytes(b"local edits")
        self.assertEqual(self.desk.handle("POST", 18767, path, {}), (409, {"status": "exists"}))
        self.assertEqual(list(self.folder.iterdir()), [output])
        self.assertEqual(output.read_bytes(), b"local edits")


if __name__ == "__main__":
    unittest.main()
