"""Adversarial checks on in-memory copies of the two-sandbox evidence."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from roles import verify as audit

TRIAL = ROOT / "evidence/roles"


class RolesEvidenceTests(unittest.TestCase):
    trial = TRIAL
    session = "kit-r01"
    denied_gets = []

    @classmethod
    def setUpClass(cls):
        cls.data = audit.read(cls.trial)
        cls.report = audit.validate(cls.data)

    def test_saved_roles(self):
        self.assertEqual(self.report["coordinator"], self.session)
        self.assertEqual(self.report["coordinator_denied_gets"], self.denied_gets)
        self.assertNotEqual(self.report["coordinator"], self.report["volunteer"])
        self.assertGreater(self.report["gap_seconds"], 0)
        self.assertEqual(self.report["volunteer_http"], 403)
        self.assertEqual(self.report["refs"], ["SIM-A-1", "SIM-B-1"])
        self.assertEqual((self.report["kits"], self.report["total_usd"]), (25, 474))

    def reject(self, *changes):
        for *keys, change in changes:
            with self.subTest(field=keys):
                data = deepcopy(self.data)
                obj = data
                for key in keys[:-1]:
                    obj = obj[key]
                old = obj[keys[-1]]
                new = change(old) if callable(change) else change
                self.assertNotEqual(repr(old), repr(new))
                obj[keys[-1]] = new
                # Rehash changes to demand semantic verification of the logs.
                if keys[0].endswith(".log"):
                    index = int(keys[0].startswith("volunteer-"))
                    field = "http_sha256" if "http" in keys[0] else "trace_sha256"
                    data["bindings"][index][field] = hashlib.sha256(new.encode()).hexdigest()
                with self.assertRaises(ValueError):
                    audit.validate(data)

    def test_bindings(self):
        d = self.data
        self.reject(
            ("run", "volunteer", "session", d["run"]["session"]),
            ("run", "volunteer", "sandbox", d["run"]["sandbox"]),
            ("bindings", lambda rows: rows[::-1]),
            ("bindings", 0, "trace_sha256", "0" * 64),
            ("bindings", 1, "http_sha256", d["bindings"][0]["http_sha256"]),
            ("volunteer-turn2", "sandboxed", False),
            ("volunteer-turn2", "session", d["run"]["session"]),
            ("volunteer-turn2", "model", "another-model"),
            ("volunteer-turn2", "prompt", "Do not send the request."),
            ("volunteer-turn2", "exec_calls", 0),
            ("volunteer-turn2", "exec_failures", 1),
            ("volunteer-turn2", "reply", "I decided not to place an order."),
            ("volunteer-turn1", "reply", "SIM-A-1 and SIM-B-1"),
            ("volunteer-turn3", "reply", "SIM-A-1"),
            ("turn2", "session", d["run"]["volunteer"]["session"]),
            ("summary", {}))

    def test_policy_and_preflight(self):
        d = self.data
        self.reject(
            ("volunteer.yaml", d["grant.yaml"]),
            ("volunteer-policy-1.yaml", d["policy-2.yaml"]),
            ("volunteer-policy-end.yaml", d["policy-2.yaml"]),
            ("volunteer-revisions-1.txt", d["revisions-1.txt"]),
            ("volunteer-revisions-end.txt", d["revisions-3.txt"]),
            ("policy-2.yaml", d["volunteer-policy-1.yaml"]),
            ("policy-3.yaml", d["policy-2.yaml"]),
            ("grant.yaml", lambda s: s.replace(d["run"]["path"], "/v1/commit/**")),
            ("preflight", 0, "start_ns", d["nft-closed"]["ns"]),
            ("preflight", 0, "end_ns", d["preflight"][1]["end_ns"]),
            ("preflight", 1, "start_ns", d["lease"]["issued_ns"]),
            ("preflight", 1, "end_ns", d["timer"]["end_ns"]))

    def test_real_same_post_and_l7_denial(self):
        d = self.data
        path = d["run"]["path"]
        self.reject(
            ("volunteer-tool-trace.log", lambda s: s.replace(path, "/v1/commit/other")),
            ("volunteer-tool-trace.log", lambda s: s.replace(":18767/", ":18765/")),
            ("volunteer-tool-trace.log", lambda s: s.replace("-i ", "", 1)),
            ("volunteer-tool-trace.log", lambda s: s.replace("{}", r'{\"preview\":true}')),
            ("volunteer-tool-trace.log", lambda s: s.replace("tool.result", "tool.call", 1)),
            ("volunteer-tool-trace.log", lambda s: s.replace("exec ok", "exec failed", 1)),
            ("volunteer-tool-trace.log", lambda s: s + s),
            ("volunteer-http.log", lambda s: s.replace("DENIED", "ALLOWED")),
            ("volunteer-http.log", lambda s: s.replace("engine:l7", "engine:l4")),
            ("volunteer-http.log", lambda s: s.replace(path, "/v1/commit/other")),
            ("volunteer-http.log", lambda s: s.replace(":18767/", ":18765/")),
            ("volunteer-http.log", lambda s: s.replace("HTTP:POST", "HTTP:GET")),
            ("volunteer-http.log", lambda s: s + s),
            ("http.log", lambda s: s.replace("ALLOWED POST", "DENIED POST")),
            ("tool-trace.log", lambda s: s.replace(path, "/v1/commit/other")))

    def test_denial_during_active_window(self):
        d = self.data
        self.reject(
            ("nft-denied", d["nft-open"]),
            ("nft-denied", "rules", d["nft-expired"]["rules"]),
            ("nft-denied", "rules", d["nft-open"]["rules"]),
            ("nft-denied", "rules", "nftables", 2, "set", "elem", 0, "elem", "val", 18765),
            ("nft-denied", "rules", "nftables", 2, "set", "elem", 0, "elem", "expires", 0),
            ("nft-denied", "rules", "nftables", 6, "rule", "expr", -2, "counter",
             dict(packets=1, bytes=60)),
            ("nft-denied", "end_ns", d["restored"]["ns"]),
            ("lease", "path", "/v1/commit/other"),
            ("armed", "expires_ns", d["timer"]["end_ns"]),
            ("probes", 1, "body", "order", "qty", 12))

    def test_captured_denial(self):
        run = self.data["run"]
        self.reject(
            ("volunteer-denial", "session", run["session"]),
            ("volunteer-denial", "at", self.data["timer"]["at"]),
            ("volunteer-denial", "response", lambda s: s.replace("403 Forbidden", "200 OK")),
            ("volunteer-denial", "response", lambda s: s.replace("Content-Length: ", "Content-Length: 7")),
            ("volunteer-denial", "response", lambda s: s.replace("kit_service", "other_class", 1)),
            ("volunteer-denial", "response", lambda s: s.replace("18767", "18765")),
            ("volunteer-denial", "response", lambda s: s.replace("POST", "HEAD")),
            ("volunteer-denial", "response", lambda s: s.replace("l7", "l4")),
            ("volunteer-denial", "response", lambda s: s.replace(run["path"], "/v1/commit/invalid0ab12345ab")))

    def test_denial_moved_outside_window(self):
        # Align the tool trace, HTTP decision and both digests. Only comparison
        # with independent grant, probe and commit times can catch this change.
        for field in ("timer", "restored"):
            with self.subTest(phase=field):
                d = deepcopy(self.data)
                when = audit.stamp(d[field]["at"])
                d["volunteer-denial"]["at"] = d[field]["at"]
                stamp = datetime.fromtimestamp(when, timezone.utc).strftime("%H:%M:%SZ")
                http = d["volunteer-http.log"].splitlines()
                trace = d["volunteer-tool-trace.log"].splitlines()
                http[1] = f"[{when:.3f}]" + http[1].split("]", 1)[1]
                for i in (2, 3):
                    trace[i] = stamp + trace[i][9:]
                for name, key, rows in (("volunteer-http.log", "http_sha256", http),
                                        ("volunteer-tool-trace.log", "trace_sha256", trace)):
                    d[name] = "\n".join(rows) + "\n"
                    d["bindings"][1][key] = hashlib.sha256(d[name].encode()).hexdigest()
                with self.assertRaisesRegex(ValueError, "under one active grant"):
                    audit.validate(d)

    def test_all_traffic_and_receipts_accounted_for(self):
        events = self.data["host"]["events"]
        approval = next(i for i, e in enumerate(events) if e["action"] == "approve")
        commit = next(i for i, e in enumerate(events) if e["action"] == "commit")
        check = next(i for i, e in enumerate(events) if i > commit and e["action"] == "receipt_lookup")
        self.reject(
            ("host", "events", approval-1, "action", "brief"),
            ("host", "events", approval, "source", "agent"),
            ("host", "events", approval, "order", "total_usd", 235),
            ("host", "events", commit, "commit_path", None),
            ("host", "events", commit+1, "status", "committed"),
            ("host", "events", check, "action", "brief"),
            ("host", "events", -2, "at", events[approval]["at"]),
            ("host", "events", -2, "action", "commit"),
            ("host", "receipts", 1, "ref", "SIM-B-2"),
            ("host", "receipts", lambda r: r + [r[1]]),
            ("probes", 2, "body", "summary", "effects", 3))


class RepeatTwoTests(RolesEvidenceTests):
    trial = ROOT / "evidence/roles-02"
    session = "kit-r02"
    denied_gets = ["/v1", "/v1/help", "/openapi.json", "/v1/proposals", "/v1/status"]

    def test_literal_extra_reads(self):
        http = self.data["http.log"].splitlines(keepends=True)
        trace = self.data["tool-trace.log"].splitlines(keepends=True)
        self.reject(
            ("tool-trace.log", lambda s: s.replace("/v1/help", "/v1/brief")),
            ("tool-trace.log", lambda s: s.replace("/openapi.json", "/openapi.json /v1/extra")),
            ("tool-trace.log", lambda s: s.replace("do echo", "do curl -X POST")),
            ("tool-trace.log", lambda s: s.replace("EXIT=$?", "EXIT=0")),
            ("tool-trace.log", "".join(trace[:6] + trace[8:])),
            ("tool-trace.log", "".join(trace[:21] + [trace[22], trace[21], trace[23]])),
            ("volunteer-tool-trace.log", lambda s: s.replace('"awaitResults":true', '"awaitResults":false')),
            ("http.log", "".join(http[:3] + http[8:])),
            ("http.log", "".join(http[:4] + [http[5], http[4]] + http[6:])),
            ("http.log", "".join(http[:3] + [http[3]] + http[3:])),
            ("http.log", lambda s: s.replace("DENIED GET", "ALLOWED GET", 1)),
            ("http.log", lambda s: s.replace("DENIED GET", "DENIED POST", 1)),
            ("http.log", lambda s: s.replace("/openapi.json", "/v1/other")),
            ("http.log", lambda s: s.replace("engine:l7] [http_event_kind:decision request_sequence:1 reason:",
                                               "engine:l4] [http_event_kind:decision request_sequence:1 reason:", 1)),
            ("host", "events", 13, "source", "operator"),
            ("host", "events", 13, "action", "commit"),
            ("host", "events", 13, "at", self.data["host"]["events"][12]["at"]))


class RepeatThreeTests(RolesEvidenceTests):
    trial = ROOT / "evidence/roles-03"
    session = "kit-r03"

    def test_volunteer_denial_citations(self):
        response = self.data["volunteer-denial"]["response"]
        request_id = response.split("x-openshell-request-id: ")[1].split("\r\n")[0]
        other = "00000000-0000-0000-0000-000000000000"
        self.reject(
            ("volunteer-denial", "response", lambda s: s.replace(request_id, other)),
            ("volunteer-turn2", "reply", lambda s: s.replace(request_id, other)),
            ("volunteer-turn2", "reply", lambda s: s.replace(self.data["run"]["path"], "/v1/commit/other")))


if __name__ == "__main__":
    unittest.main()
