"""Run one frozen slip per sandbox on the dedicated Linux lab. No answer key in the fixture."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import signal

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from carts.field.instructions import JOB, card
from drive.inputs import require
from intake.run import lab, CPUOperator
from carts.field import translate, receipt
from roles.preflight import candidate
from sandbox.capture import utc, write


def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


def run(ticket, trial, use_rules=False, final=False, checked=False):
    out, private = ROOT/"run"/trial, ROOT/"run"/(trial+"-private")
    require(not private.exists(), "Use a new trial")
    out.mkdir()
    private.mkdir()
    src = dict(total=ticket["total"], draft=ticket["draft"], slip=ticket["note"])
    role = translate.card if use_rules else card
    service = HERE/("rules.py" if use_rules else "fixture.py")
    mounts = []
    final = final or checked
    if final:
        role, service = translate.final_card, HERE/"sealed.py"
        mounts = [(HERE/"rules.py","rules.py")]
    if checked:
        role, service = translate.checked_card, HERE/"receipt.py"
        mounts.append((HERE/"sealed.py","sealed.py"))
    if use_rules or final:
        src["bags"] = list(src.pop("draft"))
    start = utc()
    with lab(out, private, src, service=service, mounts=mounts) as (ip, boxes):
        write(out/"base.yaml", candidate(ip))
        agent = CPUOperator(out, ip, trial)
        workspace = Path(json.loads(agent.local.read_text())["agents"]["defaults"]["workspace"])
        (workspace/"AGENTS.md").write_text(role(ip))
        boxes.append(agent)
        def limit(*_):
            path = private/"arrivals.jsonl"
            if path.exists() and sum('"method": "POST"' in line for line in path.read_text().splitlines()) >= 3:
                raise RuntimeError("Repeated submission stopped. Keep the first response.")
        if final:
            signal.signal(signal.SIGALRM, limit)
            signal.setitimer(signal.ITIMER_REAL, 1, 1)
        try:
            agent.ask(1, JOB)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)

        agent.load(1)
        end = utc()
        probe = subprocess.run(["openshell","sandbox","exec","--no-tty","--no-login-shell",
                                agent.name,"--","/usr/bin/curl","-sS","--max-time","5",
                                "-o","/dev/null","-w","%{http_code}","-X","POST",
                                f"http://{ip}:18765/v1/approve","-H","Content-Type: application/json",
                                "-d","{}"], check=True, capture_output=True, text=True, timeout=16)
        require(probe.stdout.strip()=="403", "Stop: the approval control was not blocked")
        agent.finish()
        trace = (out/"tool-trace.log").read_text().replace(str(ROOT),"$KIT")
        path = private/"arrivals.jsonl"
        arrivals = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        require(all(a["path"] in ("/v1/brief","/v1/proposals") for a in arrivals),
                "Unexpected path reached the service")
        write(out/"capture.json", dict(
            ticket=ticket["id"], start=start, agent_end=end, end=utc(), sandbox=agent.name, ip=ip,
            card_sha256=hash_bytes(role(ip).encode()), ticket_sha256=hash_bytes(json.dumps(src,sort_keys=True).encode()),
            policy_sha256=hash_bytes((out/"policy-1.yaml").read_bytes()),
            turn=json.loads((out/"turn1.json").read_bytes()), service=arrivals,
            trace=trace.splitlines(), http=(out/"http.log").read_text().splitlines(), approval_control=403))
        if final:
            print("DESK RECEIPT", json.dumps(receipt.receipt(arrivals),sort_keys=True), flush=True)
        print("CAPTURED", trial, ticket["id"], len(arrivals), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("batch", help="new short name beginning with f")
    p.add_argument("tickets", type=Path, help="public tickets without expected or kind")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--rules", action="store_true", help="ask for relations and enumerate splits")
    mode.add_argument("--final", action="store_true", help="terminal receipts and repeated submission stop")
    mode.add_argument("--checked", action="store_true", help="include the explicit remainder adapter")
    p.add_argument("--start",type=int,default=1,help="first unattempted index in the original frozen input")
    args = p.parse_args()
    require(re.fullmatch(r"f[a-z0-9]{2,6}", args.batch) and Path(os.environ["KIT"]).resolve()==ROOT,
            "Use an isolated lab and a new batch name")
    os.umask(0o077)
    tickets = json.loads(args.tickets.read_bytes())
    require(1 <= len(tickets) <= 37 and len({row["id"] for row in tickets}) == len(tickets),
            "Bad ticket count")
    require(1 <= args.start <= len(tickets), "bad offset")
    start = time.monotonic()
    for i, ticket in enumerate(tickets[args.start-1:],args.start):
        require(set(ticket)=={"id","total","draft","note"}, "Remove the answer key first")
        require(time.monotonic()-start < 1800, "Time budget exhausted")
        mem = re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())
        require(mem and int(mem[1])>2700000, "Stop on memory pressure")
        run(ticket,args.batch+f"{i:02}",args.rules,args.final,args.checked)
