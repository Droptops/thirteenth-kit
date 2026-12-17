"""Run a real two-agent rehearsal in the dedicated synthetic kit lab."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agent.turn import extract
from drive.board import Board
from drive.inputs import roster, require
from drive.guard import check_turn
from drive.ledger import Ledger, now_ns
from drive.prompts import prompt, NOTES
from network.lease_net import IMAGE, docker, inspect, policy
from network.run import start_gateway
from release.guard import shell
from release.run import ready
from roles.preflight import volunteer, boundary, verify_report
from roles.run import Desk
from sandbox.capture import utc, write


class Agent(Desk):
    def __init__(self, out, ip, trial, packing=False):
        super().__init__(out, ip, trial, packing)
        self.role = "volunteer" if packing else "coordinator"
        (ROOT / "run" / (trial + "-desk") / "AGENTS.md").write_text(NOTES)

    def turn(self, n, path=None):
        request = prompt(self.role, n, self.ip, path)
        raw = ROOT / "run" / f"{self.trial}-turn{n}.private.json"
        before = ready()
        start = utc()
        print(start, self.session, "turn", n, flush=True)
        try:
            with raw.open("xb") as f:
                result = subprocess.run(["openclaw", "agent", "--local", "--session-id", self.session,
                       "--timeout", "180", "--json", "--message", request],
                       env=dict(os.environ, OPENCLAW_CONFIG_PATH=str(self.local)),
                       stdin=subprocess.DEVNULL, stdout=f, timeout=225)
        except BaseException:
            if n == 1:
                try:
                    created = ready() - before
                    if len(created) == 1:
                        self.name, = created
                    else:
                        print("Inspect the dedicated lab for an incomplete sandbox.", file=sys.stderr)
                except subprocess.SubprocessError:
                    print("Cannot inspect failed sandbox. Check the dedicated lab.", file=sys.stderr)
            raise
        end, after = utc(), ready()
        if n == 1:
            self.name, = after - before
        else:
            require(after == before and self.name in after, "Sandbox changed")
        result.check_returncode()
        record = extract(raw.read_bytes(), request)
        require(record["session"] == self.session, "Unexpected session")
        write(self.out / f"{self.prefix}turn{n}.json", dict(record, start=start, end=end))
        return record["reply"]

    def finish(self):
        binding = self.collect()
        stage = "turn3" if self.prefix else "turn2"  # collect() exports the entire session tail.
        trace = ROOT / "run" / f"{self.trial}-{stage}.private.log"
        shutil.copyfile(trace, self.out / (self.prefix + "tool-trace.log"))
        return binding

    def load(self, revision, route=None):
        role = "grant" if route else "base"
        source = self.out / f"candidate-{revision}.yaml"
        write(source, policy(self.ip, route))
        if revision > 1:
            shell("policy", "set", self.name, "--policy", str(source), "--wait", "--timeout", "25")
        effective = shell("sandbox", "get", self.name, "--policy-only")
        history = shell("policy", "list", self.name)
        write(self.out / f"policy-{revision}.yaml", effective)
        write(self.out / f"revisions-{revision}.txt", history)
        require(re.search(rf"(?m)^{revision}\s+\S+\s+Loaded\b", history), "Unexpected policy revision")
        require(effective == boundary(self.ip, route, role), "Loaded coordinator grant differs from intent")
        prove(self.out, self.ip, route, role, f"policy-{revision}.yaml")


def prove(out, ip, route, role, source):
    limit = source + ".limit"
    write(out / limit, boundary(ip, route, role))
    raw = subprocess.run(["openshell-prover", "check", source, "--boundary", limit, "--output", "json"],
                         cwd=out, timeout=20, check=True, capture_output=True).stdout
    (out / (source + ".proof.json")).write_bytes(raw)
    verify_report(raw, source, limit, None, ip, route)


def exercise(args, out, private, boxes, children, containers, inputs):
    data, rows, row, original = inputs
    run = dict(start=utc(), start_ns=now_ns(), target=args.room, session="kit-" + out.name,
               volunteer=dict(session="kit-w" + out.name[1:]))
    write(out / "roster.csv", data)
    ledger = Ledger(private / "order.sqlite")
    require(ledger.seed(rows, args.room)[0] == 200, "Roster seed failed")
    cid = docker("run", "--rm", "-d", "--network", "bridge", "--label", "kit.role=isolated-order",
                 "--cap-drop", "ALL", "--read-only", "--user", f"{os.getuid()}:{os.getgid()}",
                 "-e", "KIT_ISOLATED_FIXTURE=1", "-v", f"{ROOT / 'drive'}:/app/drive:ro",
                 "-v", f"{private}:/data:rw", "-w", "/app", IMAGE, "python3", "-B", "-m", "drive.server")
    containers.append(cid)
    ip = run["ip"] = inspect(cid)["ip"]
    for _ in range(100):
        if (private / "ready").exists():
            break
        time.sleep(.05)
    require((private / "ready").exists(), "Private service did not start")
    start_gateway(out, children)
    require(not ready(), "Use a dedicated empty lab gateway")
    write(out / "volunteer.yaml", volunteer(ip))
    write(out / "base.yaml", policy(ip))
    lead, pack = Agent(out, ip, out.name), Agent(out, ip, "w"+out.name[1:], True)
    boxes.extend([lead, pack])
    board = Board(out, row, original, len(rows), run, args.model)
    if args.watch:
        from drive.view import watch
        args.viewer = watch(board.published)
    last = 0

    def emit(step, logs=""):
        nonlocal last
        time.sleep(max(0, last + args.pace - time.monotonic()))
        board.emit(step, ledger.state(), logs)
        last = time.monotonic()

    def check_event(status, path=None):
        event = ledger.state()["events"][-1]
        require(event["status"] == status and (not path or path == event["path"]), "Unexpected ledger event")
        return event

    def approve(path, order):
        require(ledger.approve(path, order, ttl=120)[0] == 200, "Exact approval failed")

    def turn(agent, n, path=None):
        reply = agent.turn(n, path)
        record = json.loads((out/f"{agent.prefix}turn{n}.json").read_text())
        log = private/"service.jsonl"
        requests = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        state = ledger.state()
        try:
            check_turn(agent.role, n, record, requests, state)
        except RuntimeError:
            write(private / "stopped.json", state)
            raise
        return reply

    emit("roster")
    turn(lead, 1)
    run["sandbox"] = lead.name
    first = check_event("draft")
    old = run["old_path"] = first["path"]
    require(first["order"] == original, "Initial proposal mismatch")
    emit("draft")
    lead.load(1)
    turn(pack, 1)
    run["volunteer"]["sandbox"] = pack.name
    pack.snapshot("1")
    prove(out, ip, None, "volunteer", "volunteer-policy-1.yaml")
    approve(old, original)
    lead.load(2, old)
    emit("approval")
    time.sleep(args.pace)

    short_hold = row["cap"] - row["students"]*18 + 1
    require(ledger.hold(args.room, short_hold)[0] == 200, "Cannot change hold")
    emit("hold")
    turn(lead, 2, old)
    check_event("stale_version", old)
    require(not ledger.receipts()["receipts"], "Short room received kits")
    emit("stale")
    write(out / "short.json", ledger.state())
    emit("short")
    time.sleep(args.pace)
    require(ledger.hold(args.room, row["hold"])[0] == 200, "Cannot restore hold")
    emit("restore")
    turn(lead, 3, old)
    state = ledger.state()
    stale, new = state["events"][-2:]
    require(stale["status"] == "stale_version" and stale["path"] == old and not state["receipts"],
            "Old approval survived")
    emit("still_stale")
    fresh = run["path"] = new["path"]
    require(new["status"] == "draft" and fresh != old and new["order"] == dict(original, version=3),
            "Fresh proposal mismatch")
    emit("redraft")
    time.sleep(args.pace)
    approve(fresh, dict(original, version=3))
    lead.load(3, fresh)
    emit("approved")
    answer = turn(pack, 2, fresh)
    denials = shell("logs", pack.name, "--since", "20m", "--source", "sandbox", "-n", "3000")
    require("403" in answer and f"DENIED POST http://{ip}:18767{fresh} " in denials
            and not ledger.receipts()["receipts"], "Volunteer refusal unconfirmed")
    emit("denied", denials)

    c = turn(lead, 4, fresh)
    committed = check_event("committed", fresh)
    log = [json.loads(line) for line in (private / "service.jsonl").read_text().splitlines()]
    require(len(ledger.receipts()["receipts"]) == 1 and committed["ref"] == f"SIM-{args.room}-3"
            and log[-2]["dropped"] and log[-2]["path"] == fresh
            and log[-1]["path"] == "/v1/receipts" and log[-1]["response"] == ledger.receipts(),
            "Missing dropped reply or direct receipt check")
    emit("committed", shell("logs", lead.name, "--since", "20m", "--source", "sandbox", "-n", "3000"))
    lead.load(4)
    require(committed["ref"] in c, "Missing coordinator readback")
    emit("recovered")
    v = turn(pack, 3)
    require(committed["ref"] in v, "Missing volunteer readback")
    emit("packed")
    pack.snapshot("end")
    write(out / "bindings.json", [lead.finish(), pack.finish()])
    write(out / "host.json", ledger.state())
    write(out / "service.json", [json.loads(line) for line in
                                 (private / "service.jsonl").read_text().splitlines()])
    run.update(end=utc(), end_ns=now_ns())
    write(out / "run.json", run)
    from drive.verify import verify
    summary = verify(out, model=args.model)
    write(out / "summary.json", summary)
    emit("verified")
    print("PASS", json.dumps(summary), flush=True)
    if args.watch:
        time.sleep(2)


def main(args):
    os.umask(0o077)
    require(os.environ.get("KIT") and Path(os.environ["KIT"]).resolve() == ROOT, "Source agent/env.sh first")
    require(re.fullmatch(r"d[0-9]{2,4}", args.run_id), "Use a fresh ID like d03")
    require(0 <= args.pace <= 5, "Pace must be between 0 and 5 seconds")
    inputs = roster(args.csv, args.room)
    primary = json.loads(Path(os.environ["OPENCLAW_CONFIG_PATH"]).read_text())["agents"]["defaults"]["model"]["primary"]
    args.model = primary.removeprefix("vllm/")
    require(primary.startswith("vllm/") and 1 <= len(args.model) <= 128
            and re.fullmatch(r"(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)?[A-Za-z0-9][A-Za-z0-9_.:-]*", args.model),
            "Expected a local vllm model alias or org/model")
    out = ROOT / "run" / args.run_id
    private = ROOT / "run" / (args.run_id + "-private")
    out.mkdir(parents=True)
    private.mkdir()
    boxes, children, containers = [], {}, []
    try:
        exercise(args, out, private, boxes, children, containers, inputs)
    finally:
        if getattr(args, "viewer", None):
            args.viewer.shutdown()
            args.viewer.server_close()
        for box in boxes:
            if hasattr(box, "name"):
                try:
                    shell("sandbox", "stop", box.name)
                except subprocess.SubprocessError:
                    print("Check sandbox", box.name, file=sys.stderr)
        for child in children.values():
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        for cid in containers:
            docker("stop", "-t", 2, cid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=ROOT / "drive/roster.csv")
    parser.add_argument("--room", default="B")
    parser.add_argument("--watch", action="store_true", help="Show a read-only board on loopback during the run")
    parser.add_argument("--run-id", default=f"d{secrets.randbelow(9000)+1000}")
    parser.add_argument("--pace", type=float, default=0, help="Minimum seconds per board event (0–5)")
    main(parser.parse_args())
