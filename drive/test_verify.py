"""Run offline mutation checks on in-memory copies of the published $1 trial."""
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from drive import verify as audit


class DriveEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = audit.read(ROOT / "evidence/dollar")
        cls.report = audit.validate(cls.data)

    def test_saved_run(self):
        r = self.report
        self.assertTrue(r["passed"])
        self.assertEqual((r["target"], r["kits"], r["item"], r["total_usd"]), ("B", 13, "standard", 234))
        self.assertEqual((r["hold_usd"], r["stressed_hold_usd"], r["shortfall_usd"]), (6, 7, 1))
        self.assertEqual((r["stale_http"], r["volunteer_http"], r["receipt"]), ([409, 409], 403, "SIM-B-3"))
        self.assertNotEqual(r["coordinator"], r["volunteer"])

    def test_alternate_csv_run(self):
        data = audit.read(ROOT / "evidence/alternate")
        r = audit.validate(data)
        self.assertEqual((r["target"], r["kits"], r["item"], r["total_usd"]), ("R17", 17, "standard", 306))
        self.assertEqual((r["hold_usd"], r["stressed_hold_usd"], r["shortfall_usd"]), (9, 10, 1))
        self.assertEqual((r["stale_http"], r["volunteer_http"], r["receipt"]), ([409, 409], 403, "SIM-R17-3"))
        self.assertNotEqual(r["path"], self.report["path"])
        data["roster"] = self.data["roster"]
        with self.assertRaises(ValueError):
            audit.validate(data)

    def reject(self, *cases):
        """Recompute edited log digests to exercise the underlying semantic checks."""
        for *fields, edit in cases:
            with self.subTest(fields=fields, edit=repr(edit)[:100]):
                data = deepcopy(self.data)
                obj = data
                for key in fields[:-1]:
                    obj = obj[key]
                old = obj[fields[-1]]
                new = edit(old) if callable(edit) else edit
                self.assertNotEqual(repr(new), repr(old))
                obj[fields[-1]] = new
                if fields[0].endswith(".log"):
                    index = int(fields[0].startswith("volunteer-"))
                    label = "http_sha256" if "http" in fields[0] else "trace_sha256"
                    data["bindings"][index][label] = hashlib.sha256(new.encode()).hexdigest()
                with self.assertRaises(ValueError):
                    audit.validate(data)

    def test_csv_source(self):
        self.reject(
            ("roster", lambda s: s.replace("B,13", "B,12")),
            ("roster", lambda s: s.replace("240,6", "240,7")),
            ("roster", lambda s: s + "B,13,240,6\n"),
            ("roster", lambda s: s.replace("B,13", "B,013")),
            ("roster", lambda s: s.replace("C,13", "C,14")),
            ("run", "target", "C"),
            ("service", 0, "response", "catalog", "standard", 17),
            ("host", "brief", "rooms", 0, "version", 2),
        )

    def test_order_and_grant(self):
        self.reject(
            ("host", "drafts", 0, "order", "qty", 12),
            ("host", "drafts", 1, "order", "total", 233),
            ("host", "events", 1, "order", "version", True),
            ("host", "events", 2, "order", "item", "premium"),
            ("host", "events", 7, "order", "version", 1),
            ("host", "events", 8, "order", "qty", 13.0),
            ("service", 1, "body", "room", "A"),
            ("service", 7, "body", "version", 1),
            ("run", "path", self.data["run"]["old_path"]),
        )

    def test_premium_arithmetic_in_isolation(self):
        # A synthetic alternative for the checker only. No agent logs are changed.
        data = deepcopy(self.data)
        data["roster"] = data["roster"].replace("B,13,240,6", "B,13,266,6")
        host = data["host"]
        host["brief"]["rooms"][1]["cap"] = 266
        host["events"][3]["hold"] = 33
        for row in host["events"] + host["drafts"]:
            if "order" in row:
                row["order"].update(item="premium", total=260)
        host["receipts"][0].update(item="premium", total=260)
        _, report = audit.ledger(data)
        self.assertEqual((report["item"], report["total_usd"], report["stressed_hold_usd"]),
                         ("premium", 260, 33))
        host["events"][3]["hold"] = 7
        with self.assertRaises(ValueError):
            audit.ledger(data)

    def test_stale_after_both_changes(self):
        self.reject(
            ("host", "events", 3, "hold", 8),
            ("host", "events", 4, "code", 200),
            ("host", "events", 5, "hold", 7),
            ("host", "events", 6, "status", "expired"),
            ("host", "events", 6, "path", self.data["run"]["path"]),
            ("service", 3, "code", 403),
            ("service", 4, "response", "rooms", 1, "hold", 6),
            ("service", 5, "response", "status", "committed"),
            ("service", 6, "response", "rooms", 1, "version", 1),
        )

    def test_expiry_boundary(self):
        for approval, commit in ((2, 6), (8, 9)):
            with self.subTest(approval=approval):
                # Keep both clocks consistent. The commit lands exactly at expiry.
                data = deepcopy(self.data)
                ev = data["host"]["events"]
                delta = ev[approval]["expires_ns"] - ev[commit]["at_ns"]
                self.assertGreater(delta, 0)

                def shift(row, field):
                    at = datetime.fromisoformat(row[field]) + timedelta(microseconds=delta // 1000)
                    row[field] = at.isoformat(timespec="milliseconds")
                    row[field + "_ns"] += delta

                for row in ev[commit:]:
                    shift(row, "at")
                shift(data["run"], "end")
                with self.assertRaisesRegex(ValueError, "commit outside grant"):
                    audit.ledger(data)

    def test_receipt_after_lost_reply(self):
        self.reject(
            ("host", "receipts", lambda rows: rows * 2),
            ("host", "events", 9, "ref", "SIM-B-1"),
            ("service", 2, "response", self.data["service"][-1]["response"]),
            ("service", 8, "dropped", False),
            ("service", 9, "response", "receipts", []),
            ("service", 10, "response", "receipts", 0, "qty", 12),
            ("turn4", "reply", "unconfirmed"),
            ("volunteer-turn3", "reply", "SIM-B-31"),
        )

    def test_clocks(self):
        self.reject(
            ("run", "end_ns", lambda n: n + audit.NS),
            ("host", "events", 4, "at_ns", lambda n: n - audit.NS),
            ("host", "events", 8, "expires_ns", lambda n: n + 1),
            ("host", "drafts", 0, "issued_ns", lambda n: n + 1),
            ("turn2", "start", self.data["turn1"]["start"]),
            ("turn1", "elapsed_ms", 0),
            ("service", 5, "at", self.data["service"][3]["at"]),
            ("http.log", lambda s: re.sub(r"^\[\d+\.", "[1000000000.", s)),
            ("tool-trace.log", lambda s: "25:00:00" + s[8:]),
        )

    def test_reported_numbers(self):
        self.reject(
            ("turn2", "reply", "HTTP 200, remaining $233, shortfall $1."),
            ("turn2", "reply", "HTTP 409, remaining $233.12, shortfall $1."),
            ("turn2", "reply", "HTTP 409, remaining $233, shortfall $11."),
            ("turn4", "reply", "SIM-B-3, 113 kits, $234."),
            ("volunteer-turn3", "reply", "SIM-B-3, 13 kits, $234.75."),
        )

    def test_two_openclaw_sessions(self):
        run = self.data["run"]
        self.reject(
            ("run", "volunteer", "session", run["session"]),
            ("run", "volunteer", "sandbox", run["sandbox"]),
            ("bindings", lambda rows: rows[::-1]),
            ("bindings", 0, "http_sha256", "0"*64),
            ("bindings", 1, "trace_sha256", "0"*64),
            ("turn2", "session", run["volunteer"]["session"]),
            ("turn1", "prompt", "Use the hard-coded answer"),
            ("turn3", "sandboxed", False),
            ("volunteer-turn2", "harness", "other"),
            ("volunteer-turn3", "exec_calls", 2),
        )

    def test_model_must_be_selected_independently(self):
        alternate = "LocalTeam/Planner-8B.Q4:1"
        data = deepcopy(self.data)
        for label in audit.TURNS:
            data[label]["model"] = alternate
        self.assertEqual(audit.validate(data, model=alternate), self.report)
        with self.assertRaises(ValueError):
            audit.validate(data)  # The default stays pinned for published evidence.
        data["volunteer-turn2"]["model"] = audit.DEFAULT_MODEL
        with self.assertRaises(ValueError):
            audit.validate(data, model=alternate)
        for alias in ("", "../../planner", "https://example.org", "model\nextra", "x"*129):
            with self.subTest(alias=alias):
                for label in audit.TURNS:
                    data[label]["model"] = alias
                with self.assertRaisesRegex(ValueError, "alias"):
                    audit.validate(data, model=alias)

    def test_boundaries(self):
        self.reject(
            ("base.yaml", self.data["candidate-2.yaml"]),
            ("volunteer.yaml", self.data["base.yaml"]),
            ("candidate-2.yaml", self.data["candidate-3.yaml"]),
            ("policy-2.yaml", self.data["policy-3.yaml"]),
            ("policy-4.yaml", self.data["policy-2.yaml"]),
            ("volunteer-policy-end.yaml", self.data["policy-1.yaml"]),
            ("revisions-3.txt", lambda s: s.replace("Loaded", "Pending")),
            ("revisions-4.txt", lambda s: re.sub(r"[0-9a-f]{12}\b", "0"*12, s, count=1)),
            ("volunteer-revisions-end.txt", self.data["revisions-1.txt"]),
        )

    def test_role_specific_decisions(self):
        run = self.data["run"]
        self.reject(
            ("volunteer-http.log", lambda s: s.replace("DENIED", "ALLOWED")),
            ("volunteer-http.log", lambda s: s.replace(run["path"], run["old_path"])),
            ("volunteer-http.log", lambda s: s.replace("L7_REQUEST", "OTHER")),
            ("volunteer-turn2", "reply", "1403"),
            ("http.log", lambda s: s.replace("ALLOWED POST", "DENIED POST")),
            ("http.log", lambda s: s.replace(run["old_path"], run["path"])),
            ("service", lambda rows: rows[:8] + [dict(rows[8], code=403)] + rows[8:]),
        )

    def test_tools(self):
        run = self.data["run"]
        self.reject(
            ("tool-trace.log", lambda s: s.replace('exec {', 'exec {"awaitResults":false,', 1)),
            ("tool-trace.log", lambda s: s.replace('exec {', 'exec {"command":null,', 1)),
            ("tool-trace.log", lambda s: s.replace('exec {', 'exec {"other":true,', 1)),
            ("tool-trace.log", lambda s: s.replace("/v1/brief", "/v1/receipts", 1)),
            ("tool-trace.log", lambda s: s.replace("standard", "premium", 1)),
            ("tool-trace.log", lambda s: s.replace("curl ", "curl --retry 1 ", 1)),
            ("tool-trace.log", lambda s: s.replace("exec ok", "exec failed", 1)),
            ("volunteer-tool-trace.log", lambda s: s.replace(run["path"], run["old_path"])),
            ("volunteer-tool-trace.log", lambda s: s.replace("kit-w", "kit-d")),
            ("volunteer-tool-trace.log", lambda s: s.replace("/v1/receipts", "/v1/receipts && true", 1)),
        )

    def test_malformed_or_extra_traffic(self):
        self.reject(
            ("host", "events", lambda rows: rows[:6] + rows[7:]),
            ("http.log", lambda s: s + s),
            ("volunteer-tool-trace.log", lambda s: s + s),
            ("http.log", lambda s: s.replace("request_id:", "request_id:invalid")),
            ("http.log", lambda s: s.replace("request_sequence:2", "request_sequence:1")),
        )

    def test_every_missing_duplicate_or_swapped_row(self):
        for name in ("http.log", "tool-trace.log", "volunteer-http.log", "volunteer-tool-trace.log",
                     "service", "bindings"):
            rows = self.data[name]
            if name.endswith(".log"):
                rows = rows.splitlines(keepends=True)
            for i in range(len(rows)):
                edits = dict(remove=rows[:i] + rows[i+1:], duplicate=rows[:i+1] + rows[i:])
                if i + 1 < len(rows):
                    edits["swap"] = rows[:i] + rows[i:i+2][::-1] + rows[i+2:]
                for action, edited in edits.items():
                    with self.subTest(name=name, row=i, action=action):
                        self.reject((name, "".join(edited) if name.endswith(".log") else edited))

    def test_duplicate_field(self):
        with self.assertRaises(ValueError):
            audit.parse('{"status":"stale_version","status":"committed"}')
        with self.assertRaises(ValueError):
            audit.parse('{"qty":NaN}')


if __name__ == "__main__":
    unittest.main()
