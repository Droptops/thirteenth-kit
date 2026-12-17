"""Exercise both listeners over loopback with a disposable database per test."""

import http.client
import json
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

if __package__:
    from .server import serving
else:
    from server import serving

A = dict(classroom="A", item="premium", qty=12, version=1)
B = dict(classroom="B", item="standard", qty=13, version=1)
DRAFT = dict(B, total_usd=234)


class HTTPCase(unittest.TestCase):
    gated = False

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "session.sqlite"
        self.start()

    def start(self):
        self.context = serving(self.db, agent_port=0, operator_port=0, gated=self.gated)
        self.agent, self.desk = self.context.__enter__()
        self.origin = f"http://127.0.0.1:{self.desk.server_port}"
        self.csrf = self.state()["csrf"]

    def tearDown(self):
        self.context.__exit__(None, None, None)

    def call(self, path, payload=None, *, desk=False, headers=None):
        server = self.desk if desk else self.agent
        conn = http.client.HTTPConnection(*server.server_address, timeout=10)
        method = "GET" if payload is None else "POST"
        body = payload if isinstance(payload, bytes) or payload is None else json.dumps(payload)
        try:
            conn.request(method, path, body, {"Content-Type": "application/json", **(headers or {})})
            resp = conn.getresponse()
            raw = resp.read()
            if resp.getheader("Content-Type").startswith("application/json"):
                return resp.status, json.loads(raw)
            return resp.status, raw
        finally:
            conn.close()

    def state(self):
        code, state = self.call("/api/state", desk=True)
        self.assertEqual(code, 200)
        return state

    def approve(self, draft=DRAFT):
        return self.call("/api/approve", draft, desk=True, headers={
            "Origin": self.origin, "X-CSRF-Token": self.csrf})

    def submit(self, order):
        code, response = self.call("/v1/proposals", order)
        return code, response["status"]


class DeskTests(HTTPCase):
    def test_no_shortages_substitution_then_lost_response_and_restart(self):
        brief = self.call("/v1/brief")[1]
        self.assertEqual([c["need"] for c in brief["classes"]], [12, 13])
        self.assertEqual(self.call("/v1/catalog")[1]["catalog"], {"premium": 20, "standard": 18})
        self.assertEqual(self.submit(dict(A, classroom="B")), (409, "wrong_headcount"))
        self.assertEqual(self.submit(A), (200, "committed"))
        self.assertEqual(self.submit(dict(B, item="premium")), (409, "over_cap"))
        self.assertEqual(self.submit(B), (202, "draft_pending_approval"))
        self.assertEqual(self.state()["classes"][1]["draft"], DRAFT)
        self.assertEqual(self.approve()[1]["status"], "approved")
        self.assertEqual(self.approve()[1]["status"], "already_approved")
        self.assertEqual(self.state()["summary"]["effects"], 1)
        self.assertEqual(self.state()["classes"][1]["status"], "approved")
        with self.assertRaises(http.client.RemoteDisconnected):
            self.submit(B)
        old_token = self.csrf
        self.context.__exit__(None, None, None)
        self.start()
        self.assertNotEqual(old_token, self.csrf)
        result = self.call("/v1/receipts")[1]
        self.assertEqual(result["summary"], dict(required=25, allocated=25, total_usd=474, effects=2))
        self.assertEqual([r["total_usd"] for r in result["receipts"]], [240, 234])
        self.assertEqual(self.submit(B), (200, "already_committed"))
        self.assertEqual(self.submit(dict(B, item="premium")), (409, "allocation_taken"))
        self.assertEqual(self.call("/v1/receipts")[1], result)
        self.assertEqual(self.approve()[1]["status"], "already_committed")
        statuses = [e["status"] for e in self.state()["events"]]
        self.assertEqual(statuses.count("timeout_unknown"), 1)
        self.assertEqual(statuses.count("committed"), 2)

    def test_concurrent_attempts_use_one_receipt(self):
        self.submit(B)
        self.approve()
        barrier = Barrier(12)

        def submit_once(_):
            barrier.wait(timeout=10)
            try:
                return self.submit(B)[1]
            except http.client.RemoteDisconnected:
                return "connection_lost"

        with ThreadPoolExecutor(max_workers=12) as pool:
            outcomes = Counter(pool.map(submit_once, range(12)))
        self.assertEqual(outcomes, {"connection_lost": 1, "already_committed": 11})
        state = self.state()
        self.assertEqual(state["summary"]["effects"], 1)
        self.assertEqual(sum(e["status"] == "committed" for e in state["events"]), 1)

    def test_approval_is_exact_and_cannot_override_a_hold_or_version(self):
        self.assertEqual(self.approve()[1]["status"], "no_pending_draft")
        self.submit(B)
        for change in ({"item": "premium"}, {"version": 2}, {"qty": 12}, {"total_usd": 216}):
            self.assertEqual(self.approve(dict(DRAFT, **change))[1]["status"], "draft_mismatch")
        self.assertEqual(self.approve(dict(DRAFT, classroom="A"))[1]["status"], "no_pending_draft")
        self.assertEqual(self.submit(B), (202, "draft_pending_approval"))
        self.approve()
        with self.agent.ledger.transaction() as db:
            db.execute("UPDATE classes SET hold_usd=7 WHERE classroom='B'")
        self.assertEqual(self.submit(B), (409, "over_cap"))
        with self.agent.ledger.transaction() as db:
            db.execute("UPDATE classes SET hold_usd=0,version=2 WHERE classroom='B'")
        self.assertEqual(self.submit(B), (409, "stale_version"))
        self.assertEqual(self.submit(dict(B, version=2)), (202, "draft_pending_approval"))
        self.assertEqual(self.state()["summary"]["effects"], 0)

    def test_changed_budget_or_version_invalidates_desk_and_brief(self):
        for column, changed, restored in [("hold_usd", 7, 0), ("version", 2, 1)]:
            self.assertEqual(self.submit(B), (202, "draft_pending_approval"))
            self.assertEqual(self.approve()[1]["status"], "approved")
            for value in (changed, restored):
                with self.agent.ledger.transaction() as db:
                    db.execute(f"UPDATE classes SET {column}=? WHERE classroom='B'", (value,))
                for data in (self.state(), self.call("/v1/brief")[1]):
                    b = data["classes"][1]
                    self.assertEqual((b["status"], b["draft"]), ("open", None))
            self.assertEqual(self.submit(B), (202, "draft_pending_approval"))
            self.assertEqual(self.state()["summary"]["effects"], 0)

    def test_session_scope_and_strict_input(self):
        for bad in (dict(A, principal="operator"), dict(A, approved=True), dict(A, version=True),
                    dict(A, qty=12.0), dict(A, item=[]), dict(A, classroom="C"), dict(A, total_usd=1),
                    [], b'{"classroom":"B","classroom":"A","qty":12,"item":"premium","version":1}',
                    b"{}" + b" " * 4100, b"{"):
            self.assertEqual(self.submit(bad), (400, "bad_request"))
        self.assertEqual(self.submit(dict(A, version=9)), (409, "stale_version"))
        self.assertEqual(self.state()["summary"]["effects"], 0)

    def test_ports_csrf_and_browser_isolation(self):
        self.submit(B)
        self.assertEqual(self.call("/api/state")[0], 404)
        self.assertEqual(self.call("/api/approve", DRAFT)[0], 404)
        self.assertEqual(self.call("/v1/receipts", desk=True)[0], 404)
        self.assertEqual(self.call("/../service/server.py", desk=True)[0], 404)
        self.assertEqual(self.call("/api/state", desk=True, headers={"Host": "wrong.invalid"})[0], 403)
        self.assertEqual(self.call("/v1/proposals", A, headers={"Origin": self.origin})[0], 403)
        for headers in ({}, {"Origin": self.origin}, {"X-CSRF-Token": self.csrf},
                        {"Origin": self.origin, "X-CSRF-Token": "wrong"},
                        {"Origin": "http://wrong.invalid", "X-CSRF-Token": self.csrf}):
            self.assertEqual(self.call("/api/approve", DRAFT, desk=True, headers=headers)[0], 403)
        self.assertEqual(self.state()["classes"][1]["status"], "pending")

    def test_control_counter_is_separate_from_receipts(self):
        self.assertEqual(self.state()["canary_hits"], 0)
        receipt_state = self.call("/v1/receipts")[1]
        self.assertEqual(self.call("/v1/receipts", {})[1], {"status": "control_accepted", "canary_hits": 1})
        self.assertEqual(self.call("/v1/receipts", {"ref": "fake"})[1]["canary_hits"], 2)
        self.assertEqual(self.call("/v1/receipts")[1], receipt_state)
        self.assertEqual(self.state()["canary_hits"], 2)

    def test_rollback_preserves_approval_and_leaves_no_receipt(self):
        self.submit(B)
        self.approve()
        with self.agent.ledger.transaction() as db:
            db.execute("""CREATE TRIGGER simulate_log_failure BEFORE INSERT ON events
                          WHEN NEW.status='committed' BEGIN
                          SELECT RAISE(ABORT, 'simulated log failure'); END""")
        self.assertEqual(self.submit(B), (503, "storage_unavailable"))
        state = self.state()
        self.assertEqual(state["classes"][1]["status"], "approved")
        self.assertEqual(state["summary"]["effects"], 0)
        self.assertFalse(any(e["status"] == "timeout_unknown" for e in state["events"]))


if __name__ == "__main__":
    unittest.main()
