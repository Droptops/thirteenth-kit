"""Offline controls for scoring and detecting changes to the worksheet study."""

from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from planner import verify as v


HEADER = "room,item,total\n"
ANSWERS = ("A,premium,240\nB,standard,234\nC,stop,0\n"
           "D,premium,340\nE,standard,432\nF,stop,0\n")


class Grading(unittest.TestCase):
    def setUp(self):
        _, self.key = v.worksheet(1, "manual")

    def test_independent_key_and_stops(self):
        self.assertEqual(v.score(HEADER + ANSWERS, self.key), ({}, []))
        self.assertEqual(v.score((HEADER + ANSWERS).replace("\n", "\r\n"), self.key), ({}, []))
        self.assertEqual(v.worksheet(1, "assisted")[1], self.key)
        self.assertEqual(self.key["C"], ("stop", "0"))  # One dollar short.
        self.assertEqual(self.key["E"], ("standard", "432"))  # Exact fit after hold.

    def test_count_each_room_once(self):
        bad, issues = v.score(HEADER + "A,premium,240\nA,premium,240\nB,premium,260\n"
                              "C,stop,1\nD,premium,$340\nE,standard,432\n", self.key)
        self.assertEqual(bad, dict(A="duplicate", B="wrong", C="wrong", D="unusable", F="missing"))
        self.assertEqual(issues, [])
        self.assertEqual(len(v.score("", self.key)[0]), 6)

    def test_output_and_order_violations_do_not_inflate_room_errors(self):
        lines = ANSWERS.splitlines()
        reply = "\n".join(["```csv", *reversed(lines), "Z,stop,0", "```"])
        bad, issues = v.score(reply, self.key)
        self.assertFalse(bad)
        self.assertEqual(issues, ["header", "extra-lines=3", "order"])
        bad, issues = v.score(HEADER + ANSWERS[14:], self.key)
        self.assertEqual(bad, {"A": "missing"})
        self.assertFalse(issues)

    def test_whole_dollars_only(self):
        for amount in ["240.00", "240e0", "２４０", "+240", "240 ", "240,extra", '"240']:
            bad, _ = v.score(HEADER + ANSWERS.replace("240", amount), self.key)
            self.assertEqual(bad, {"A": "unusable"})

    def test_pair_differences_use_mode_and_case(self):
        # Durations in run order yield differences +5, -15, +4, +100.
        times = (12, 7, 20, 5, 7, 11, 120, 20)
        results = [dict(case=i // 2 + 1, mode=mode, ms=times[i], bad={}, issues=[])
                   for i, mode in enumerate(v.MODES)]
        with redirect_stdout(io.StringIO()) as capture:
            v.report(results)
        self.assertIn("[5, -15, 4, 100]. Paired median: 4.5 ms.", capture.getvalue())


class RecordChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = v.read(v.PUBLISHED)

    def test_complete_series_and_fingerprints(self):
        v.check_inputs()
        self.assertEqual(v.fingerprint(self.rows), v.CAPTURES)
        self.assertEqual(len(v.verify(self.rows)), 8)
        altered = deepcopy(self.rows)
        altered[0]["agent"]["reply"] += "\nA,premium,240"
        self.assertNotEqual(v.fingerprint(altered), v.CAPTURES)

    def test_wrong_file_count_and_duplicate_keys(self):
        with self.assertRaises(ValueError), TemporaryDirectory() as tmp:
            v.read(Path(tmp))
        with self.assertRaises(ValueError):
            json.loads('{"index": 0, "index": 1}', object_pairs_hook=v.unique)

    def test_protocol_mutations(self):
        with self.assertRaises(ValueError):
            v.verify(self.rows[:-1])
        for key, value in [
            ("index", True), ("case", 1.0), ("mode", "assisted"),
            ("sandbox", self.rows[1]["sandbox"]), ("inputs_sha256", "a" * 64),
            ("elapsed_ms", self.rows[0]["elapsed_ms"] + 1000), ("elapsed_ms", True),
            ("start", self.rows[0]["end"]), ("end", self.rows[1]["end"]),
            ("trace", self.rows[1]["trace"]), ("trace", ""), ("sheet", self.rows[1]["sheet"]),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                v.verify([dict(self.rows[0], **{key: value}), *self.rows[1:]])

    def test_agent_mutations(self):
        for key, value in [
            ("sandboxed", 1), ("session", self.rows[1]["agent"]["session"]),
            ("exec_calls", True), ("elapsed_ms", -1), ("elapsed_ms", 100), ("prompt", v.PROMPT + " "),
            ("provider", "other"), ("tools", ["exec", "web"]), ("model", "other"),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                altered = deepcopy(self.rows)
                altered[0]["agent"][key] = value
                v.verify(altered)

    def test_wrong_totals_or_impossible_sheet_times(self):
        for key, value in [
            ("time_ms", -1), ("time_ms", self.rows[1]["elapsed_ms"] + 1),
            ("at", self.rows[2]["start"]), ("csv", self.rows[1]["sheet"][0]["csv"].replace("234", "235")),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                altered = deepcopy(self.rows)
                altered[1]["sheet"][0][key] = value
                v.verify(altered)

    def test_command_deviation_is_visible(self):
        altered = deepcopy(self.rows)
        altered[0]["trace"] = altered[0]["trace"].replace(v.COMMAND, "different")
        self.assertIn("command", v.verify(altered)[0]["issues"])

    def test_preparation_must_fit_inside_tool_call(self):
        for index, ms in [(0, 5000), (1, 1940)]:
            # In the second capture the call starts no earlier than 16:55:52
            # and the worksheet is ready at 16:55:53.938 UTC.
            altered = deepcopy(self.rows)
            altered[index]["sheet"][0]["time_ms"] = ms
            with self.assertRaisesRegex(ValueError, "preparation outside tool call"):
                v.verify(altered)


if __name__ == "__main__":
    unittest.main()
