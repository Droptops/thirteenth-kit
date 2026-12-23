"""Run the two-shift reconciliation in a dedicated lab. There is no vendor connection."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from drive.inputs import require
from handoff.run import confirm, request, run_shell
from network.lease_net import IMAGE, docker, inspect
from network.run import start_gateway
from intake.desk import start, digest, route, old_file, review
from release.guard import await_file
from release.run import ready
from roles.preflight import candidate
from sandbox.capture import utc, write
from closeout.instructions import MODEL, NOTES
from intake.prompts import prompts
from packing.run import Packer


@contextmanager
def lab(out,private,src, *, service=HERE/"desk.py", mounts=()):
    children, boxes = {}, []
    args = ["run","--rm","-d","--network","bridge","--label","kit.role=isolated-order","--label","kit.task=local-packing",
            "--cap-drop","ALL","--read-only","--user",f"{os.getuid()}:{os.getgid()}",
            "-e","KIT_PACKING=1","-v",f"{private}:/data:rw"]
    write(private/"case.json",src)
    for host, name in [(ROOT/"packing/server.py", "server.py"), (service,"plan.py"), *mounts,
                       (private/"case.json","case.json")]:
        args.extend(["-v",f"{host}:/app/{name}:ro"])
    cid=docker(*args,"-w","/app",IMAGE,"python3","-B","server.py")
    try:
        ip=inspect(cid)["ip"]
        await_file(private/"ready",12)
        start_gateway(out,children)
        require(not ready(),"Expected a dedicated, empty gateway")
        yield ip,boxes
    finally:
        for box in boxes:
            if getattr(box,"name",None):
                try:
                    run_shell("sandbox","stop",box.name)
                except subprocess.SubprocessError:
                    print("Check sandbox",box.name,file=sys.stderr)
        for child in children.values():
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        docker("stop","-t",2,cid)


class CPUOperator(Packer):
    """Allow time for CPU inference in a fresh local session."""
    def ask(self, n, message):
        from agent.turn import extract
        raw = ROOT / "run" / f"{self.trial}-{n}.private.json"
        before = ready()
        print(utc(), self.session, n, flush=True)
        start = utc()
        try:
            with raw.open("xb") as f:
                subprocess.run(["openclaw", "agent", "--local", "--session-id", self.session,
                                "--timeout", "390", "--json", "--message", message],
                               env=dict(os.environ, OPENCLAW_CONFIG_PATH=str(self.local)),
                               stdin=subprocess.DEVNULL, stdout=f, timeout=425, check=True)
        finally:
            after = ready()
            if n == 1 and len(after - before) == 1:
                self.name, = after - before
        require(self.name in after and (n == 1 or before == after), "Sandbox changed")
        record = extract(raw.read_bytes(), message)
        require(record["session"] == self.session, "Unexpected session")
        write(self.out / f"{self.prefix}turn{n}.json", dict(record, start=start, end=utc()))
        print(record["reply"][:200], flush=True)
        return record["reply"]


def run(out,private,ip,boxes,src, *, old_file=old_file, prompts=prompts, review=review,
        instructions=NOTES, scenario="intake"):
    old = old_file(src)
    before = route(old)
    prompt1,prompt2 = prompts(ip,before)
    write(out/"base.yaml",candidate(ip))
    packer = CPUOperator(out,ip,out.name)
    desk = Path(json.loads(packer.local.read_text())["agents"]["defaults"]["workspace"])
    (desk/"AGENTS.md").write_text(instructions)
    boxes.append(packer)
    log = dict(start=utc(),ip=ip,model=MODEL,source_sha256=src["sheet"],scenario=scenario,
               old=before,policies=[],probes=[])
    def arrivals():
        return [json.loads(x) for x in (private/"arrivals.jsonl").read_text().splitlines()]
    def load(path):
        log["policies"].append(confirm(packer,ip,path,out,update=True))
        print(utc(),"policy",packer.rev,path or "closed",flush=True)
    def probe(path,expect):
        r = request(packer.name,ip,path,body="{}")
        log["probes"].append(dict(route=path,**r))
        require(r["status"]==expect and r["exit"]==0,"Unexpected control status")
        print(utc(),"probe",path,r["status"],flush=True)
    packer.ask(1,prompt1)
    packer.load(1)
    rows=arrivals()
    require([r["path"] for r in rows]==["/v1/brief","/v1/catalog","/v1/proposals"]
            and all(r["code"]==200 for r in rows),"Stop before granting export")
    # Rebuild the proposed export independently on the supervisor before granting its path.
    planned, shifts = review(src, rows[-1]["body"])
    after = route(planned)
    log["current"] = after
    require(rows[-1]["response"]["sha256"] == digest(planned), "Desk and supervisor disagree")
    log["sandbox"]=packer.name
    load(after)
    packer.ask(2,prompt2)
    require((private/"review.csv").read_bytes()==planned and not (private/"control.csv").exists(),
            "Unexpected export")
    require([r["path"] for r in arrivals()[3:]]==["/v1/receipts",after],"Unexpected arrivals")
    # Agent turns are over. Test the identical stale request from the identical sandbox.
    log["agent_end"]=utc()
    probe(before,403)
    load(before)
    probe(before,200)
    require((private/"control.csv").read_bytes()==old,"Control file mismatch")
    load(None)
    probe(after,403)
    probe(before,403)
    binding = packer.finish()
    trace = out/"tool-trace.log"
    trace.write_bytes(trace.read_bytes().replace(str(ROOT).encode(),b"$KIT"))
    binding["trace_sha256"]=digest(trace.read_bytes())
    log.update(binding=binding,end=utc(),export_sha256=digest(planned),control_sha256=digest(old))
    write(out/"service.json",arrivals())
    write(out/"run.json",log)
    shutil.copyfile(private/"review.csv",out/"review.csv")
    for label, data in shifts.items():
        (out/f"shift-{label}.txt").write_bytes(data)
    if scenario == "intake":
        write(out/"notes.json", src["notes"])
    print("EXPORTED",log["export_sha256"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("trial")
    p.add_argument("notes", type=Path)
    args = p.parse_args()
    trial = args.trial
    src = start((ROOT/"packing/plan.csv").read_bytes(), json.loads(args.notes.read_text(encoding="utf8")))
    require(re.fullmatch("i[0-9]{3,5}",trial) and Path(os.environ["KIT"]).resolve()==ROOT,"Check lab and ID")
    os.umask(0o077)
    out,private=ROOT/"run"/trial,ROOT/"run"/(trial+"-private")
    out.mkdir()
    private.mkdir()
    with lab(out,private,src) as (ip,boxes):
        run(out,private,ip,boxes,src)
