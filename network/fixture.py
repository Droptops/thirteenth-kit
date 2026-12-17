"""Split the synthetic service across ports in a disposable private network."""

import argparse
from contextlib import ExitStack, closing, contextmanager
import http.client
import json
import os
from pathlib import Path
import secrets
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from service.lease import LeasedLedger
from service.server import AGENT_READS, COMMIT_PATH, Handler, LocalHTTP, WEB, unique_keys


AGENT, DESK, COMMIT = 18765, 18766, 18767
LOCAL = "127.0.0.1"
ORDER = dict(classroom="B", item="standard", qty=13, version=1, total_usd=234)


class Agent(Handler):
    def agent(self, ledger):
        if ((self.command == "GET" and self.path in AGENT_READS)
                or (self.command == "POST" and self.path == "/v1/proposals")):
            return super().agent(ledger)
        self.reply(404, {"status": "not_found"})


class Commit(Handler):
    # An idle connection opened during the lease must be usable for the
    # post-deadline probe. Only this listener supports persistent HTTP.
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def agent(self, ledger):
        if self.command == "POST" and COMMIT_PATH.fullmatch(self.path):
            return super().agent(ledger)
        self.reply(404, {"status": "not_found"})

    def reply(self, code, obj):
        if code >= 400:
            self.close_connection = True
        super().reply(code, obj)

    def end_headers(self):
        if self.close_connection:
            self.send_header("Connection", "close")
        super().end_headers()


@contextmanager
def serving(db, lease_dir, *, isolated=False):
    if isolated and os.environ.get("KIT_ISOLATED_FIXTURE") != "1":
        raise ValueError("Start this fixture only inside its isolated container")
    if any(Path(p).resolve().is_relative_to(WEB) for p in (db, lease_dir)):
        raise ValueError("Keep trial files outside the web directory")
    addr = "0.0.0.0" if isolated else LOCAL
    ledger = LeasedLedger(db, lease_dir)
    with ExitStack() as stack:
        def listener(host, port, handler):
            http = stack.enter_context(LocalHTTP((host, port if isolated else 0), handler))
            http.ledger = ledger
            http.operator = handler is Handler
            return http

        agent = listener(addr, AGENT, Agent)
        desk = listener(LOCAL, DESK, Handler)
        desk.csrf = secrets.token_urlsafe(32)
        commit = listener(addr, COMMIT, Commit)
        for http in (agent, desk, commit):
            threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True).start()
            stack.callback(http.shutdown)
        yield agent, desk, commit


def approve(port=DESK):
    """A separate local process calls the ordinary desk API with its CSRF token."""
    def call(order=None, csrf=None):
        method, path = ("GET", "/api/state") if order is None else ("POST", "/api/approve")
        headers, body = {}, None
        if order is not None:
            headers = {"Origin": f"http://{LOCAL}:{port}", "X-CSRF-Token": csrf,
                       "Content-Type": "application/json"}
            body = json.dumps(order)
        with closing(http.client.HTTPConnection(LOCAL, port, timeout=5)) as client:
            client.request(method, path, body, headers)
            response = client.getresponse()
            if response.status != 200:
                raise ValueError(f"Desk returned HTTP {response.status}")
            return json.loads(response.read(), object_pairs_hook=unique_keys)

    def check(state, status):
        a, b = state["classes"]
        receipt = a["receipt"]
        expected = dict(classroom="A", item="premium", qty=12, version=1,
                        total_usd=240, ref="SIM-A-1")
        if (a["status"] != "committed" or not receipt or not receipt.get("at")
                or receipt != dict(expected, at=receipt["at"]) or b["status"] != status
                or b["receipt"] is not None or b["draft"] != ORDER
                or not COMMIT_PATH.fullmatch(b["commit_path"])):
            raise ValueError("Expected A's exact receipt and B's exact draft")
        return b["commit_path"]

    state = call()
    path = check(state, "pending")
    if (call(ORDER, state["csrf"]) != dict(status="approved", order=ORDER)
            or check(call(), "approved") != path):
        raise ValueError("Unable to confirm approval of the original draft")
    return dict(path=path, order=ORDER)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path)
    cli.add_argument("--lease-dir", type=Path)
    cli.add_argument("--approve", action="store_true", help="Approve the exact draft via localhost")
    args = cli.parse_args()
    if os.environ.get("KIT_ISOLATED_FIXTURE") != "1":
        cli.error("Requires KIT_ISOLATED_FIXTURE=1 in the dedicated container")
    if args.approve:
        if args.db or args.lease_dir:
            cli.error("Use --approve alone")
        print(json.dumps(approve()))
        return
    if not args.db or not args.lease_dir:
        cli.error("Supply --db and --lease-dir for a fresh trial")
    with serving(args.db, args.lease_dir, isolated=True):
        print(f"Ready. Agent {AGENT}, local operator {DESK}, commit {COMMIT}.", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
