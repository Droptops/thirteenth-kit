"""Run the Phoenix packing exercise in a dedicated lab. There is no vendor connection."""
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
from drive.run import Agent
from handoff.run import Shift, confirm, request, run_shell
from network.lease_net import IMAGE, docker, inspect
from network.run import start_gateway
from packing.plan import SOURCE, digest, route, brief, sheet, corrected
from release.guard import await_file
from release.run import ready
from roles.preflight import candidate
from sandbox.capture import utc, write
from packing.instructions import MODEL, NOTES, prompts


class Packer(Agent):
    ask = Shift.ask

    def __init__(self,out,ip,trial):
        super().__init__(out,ip,trial)
        self.rev = 1
        cfg = json.loads(self.local.read_text())
        prefs = cfg["agents"]["defaults"]
        (Path(prefs["workspace"])/"AGENTS.md").write_text(NOTES)
        prefs["model"]["primary"] = "vllm/"+MODEL
        prefs["thinkingDefault"] = "off"
        provider = cfg["models"]["providers"]["vllm"]
        require(provider["baseUrl"].startswith("http://127.0.0.1:"),"Use loopback inference")
        provider["models"][0].update(id=MODEL,name=MODEL,reasoning=False,contextWindow=32768)
        self.local.write_text(json.dumps(cfg))


@contextmanager
def lab(out,private):
    children, boxes = {}, []
    args = ["run","--rm","-d","--network","bridge","--label","kit.role=isolated-order","--label","kit.task=local-packing",
            "--cap-drop","ALL","--read-only","--user",f"{os.getuid()}:{os.getgid()}",
            "-e","KIT_PACKING=1","-v",f"{private}:/data:rw"]
    for name in ["server.py","plan.py","sources.json"]:
        args.extend(["-v",f"{HERE/name}:/app/{name}:ro"])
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


def run(out,private,ip,boxes):
    src = json.loads(SOURCE.read_text())
    old = sheet(src,brief(src)["baseline_per_kit"],control=True)
    planned = sheet(src,src["items"])
    before,after = route(old),route(planned)
    prompt1,prompt2 = prompts(ip,before)
    write(out/"base.yaml",candidate(ip))
    packer = Packer(out,ip,out.name)
    boxes.append(packer)
    log = dict(start=utc(),ip=ip,model=MODEL,source_sha256=digest(SOURCE.read_bytes()),
               old=before,current=after,policies=[],probes=[])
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
    require(sheet(src,corrected(src,rows[-1]["body"]))==planned,"Unexpected worksheet")
    log["sandbox"]=packer.name
    load(after)
    packer.ask(2,prompt2)
    require((private/"plan.csv").read_bytes()==planned and not (private/"control.csv").exists(),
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
    shutil.copyfile(private/"plan.csv",out/"plan.csv")
    print("EXPORTED",log["export_sha256"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("trial")
    trial=p.parse_args().trial
    require(re.fullmatch("k[0-9]{3,5}",trial) and Path(os.environ["KIT"]).resolve()==ROOT,"Check lab and ID")
    os.umask(0o077)
    out,private=ROOT/"run"/trial,ROOT/"run"/(trial+"-private")
    out.mkdir()
    private.mkdir()
    with lab(out,private) as (ip,boxes):
        run(out,private,ip,boxes)
