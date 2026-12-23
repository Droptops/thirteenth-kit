"""Matched grants, only for the isolated synthetic shop. Never accesses vendor accounts."""
import argparse
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Barrier
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from handoff import run as h
from drive.inputs import require
from drive.ledger import Ledger, now_ns
from sandbox.capture import utc, write


def headroom():
    free=int(re.search(r"MemAvailable:\s+(\d+)",Path("/proc/meminfo").read_text())[1])
    require(free>2800000,"stop on memory pressure")
    return free


def inspect_shop(db):
    return json.loads(subprocess.check_output(
        [sys.executable, "-B", str(Path(__file__).with_name("observe.py")),str(db.path)],timeout=5))


def activate(private, slot):
    (private/(slot+".drop")).touch(exist_ok=False)
    new = private/"active.new"
    write(new, slot)
    new.replace(private/"active")


def snapshot(boxes, ip, path, work, dest, update):
    # The caller must complete the readbacks before entering the next phase.
    headroom()
    stamp = now_ns()
    policies = {}
    for role in "AB":
        policies[role] = h.confirm(boxes[role], ip, path if role in dest else None,
                                  work, update=role in update)
    return dict(owners=dest, start_ns=stamp, end_ns=now_ns(), policies=policies)


def exercise(private, slot, ip, boxes, path, work, db, order, outgoing, mode):
    other = "B" if outgoing=="A" else "A"
    activate(private, slot)
    stages = [snapshot(boxes,ip,path,work,outgoing,outgoing)]
    if mode=="transfer":
        stages.append(snapshot(boxes,ip,path,work,"",outgoing))
    allowed = "AB" if mode=="kept" else other
    stages.append(snapshot(boxes,ip,path,work,allowed,other))
    code, grant = db.approve(path, order, ttl=120)
    require(code==200 and not db.receipts()["receipts"], "no fresh approval")
    initial=inspect_shop(db)
    require(not initial["refs"] and initial["arrivals"]==0,"busy shop")
    actions=[]
    for who in (outgoing,other):
        before=h.service(private,slot)
        t=now_ns()
        result=h.request(boxes[who].name,ip,path,"{}")
        end=now_ns()
        observed=h.service(private,slot)
        row=db.receipts()["receipts"]
        permitted=who in allowed
        expect=403 if not permitted else (502 if not before else 200)
        witness=inspect_shop(db)
        require(len(observed)==witness["arrivals"] and len(row)==len(witness["refs"]),"shop disagreement")
        actions.append(dict(witness=witness, who=who, sandbox=boxes[who].name, revision=boxes[who].rev,
                            method="POST", path=path, body_sha256=hashlib.sha256(b"{}").hexdigest(),
                            start_ns=t, end_ns=end, http=result, prior=len(before),
                            after=len(observed), receipts=row, checked_ns=now_ns()))
        require(t>=grant["issued_ns"] and end<grant["expires_ns"],"approval no longer current")
        require(result["status"]==expect and result["exit"]==0, f"unexpected status {result}")
        require(len(observed)==len(before)+int(permitted) and len(row)==int(bool(observed)),
                "arrival or receipt count")
        if permitted:
            require(observed[-1]["response"]["status"]==("already_committed" if before else "committed")
                    and observed[-1]["dropped"]==(not before),"unexpected ledger effect")
        print(utc(),slot,mode,who,result["status"],"arrived",len(observed),"receipts",len(row),flush=True)
    reads={r:h.request(boxes[r].name,ip) for r in "AB"}
    require(all(a["status"]==200 and a["reply"]==db.receipts() for a in reads.values()),"readback")
    stages.append(snapshot(boxes,ip,path,work,"",allowed))
    return dict(initial=initial,mode=mode, slot=slot, phases=stages, calls=actions, reads=reads,
                service=h.service(private,slot), ledger=db.state())


def paired(out,private,ip,boxes,work,i):
    start=utc()
    qty=13 if i==0 else 6+(i*7)%31
    hold=i%9
    roster=[dict(room="B", students=qty, hold=hold, cap=qty*18+hold)]
    base=Ledger(private/f"seed-{i}.sqlite")
    require(base.seed(roster,"B")[0]==200,"seed")
    code,draft=base.propose(dict(room="B",qty=qty,item="standard",version=1))
    require(code==200,"draft")
    outgoing="AB"[(i-1)%2] if i else "A"
    modes=["kept","transfer"]
    if i and (i-1)%4 in (1,2):
        modes.reverse()
    record=dict(pair=i, ip=ip, start=start, outgoing=outgoing, route=draft["path"],
                order=draft["order"], boxes={k:v.name for k,v in boxes.items()}, arms=[])
    for j,mode in enumerate(modes):
        slot=f"{2*i+j:03}"
        db=Ledger(shutil.copyfile(base.path,private/(slot+".sqlite")))
        arm=exercise(private,slot,ip,boxes,draft["path"],work,db,draft["order"],outgoing,mode)
        record["arms"].append(arm)
        write(private/(slot+".record.json"),arm)
    # Snapshot complete request windows. An audit must account for every line.
    for _ in range(8):
        events={k:[l for l in h.http(v) if l not in v.seen] for k,v in boxes.items()}
        if all(len(v)>=4 for v in events.values()):
            break
        time.sleep(.5)
    record["events"]=events
    record["policies"]={p.name:p.read_text() for p in work.glob("*.effective.yaml")
                        if any(p.name==b["policy"] for a in record["arms"] for s in a["phases"]
                               for b in s["policies"].values())}
    record["end"]=utc()
    write(out/f"{i:02}.json",record)
    for k,v in events.items():
        require(len(v)==4,"unexpected event count")
        boxes[k].seen.update(v)
    print("CAPTURED",out.name,i,start,record["end"],flush=True)


def lane(name, indexes, shared=False, stop=None, barrier=None):
    out=ROOT/"run"/name
    private=ROOT/"run"/(name+"-private")
    out.mkdir()
    private.mkdir()
    work=private/"policies"
    work.mkdir()
    start=time.monotonic()
    with h.lab(out,private,shared=shared) as (ip,cleanup):
        write(work/"read.yaml",h.volunteer(ip))
        boxes={}
        for role in "AB":
            box=SimpleNamespace(name=f"shift-{name}-{role.lower()}",rev=1,seen=set())
            h.run_shell("sandbox","create","--name",box.name,"--from",h.IMAGE,
                        "--policy",str(work/"read.yaml"),"--no-auto-providers","--detach")
            cleanup.append(box)
            boxes[role]=box
            h.confirm(box,ip,None,work,update=False)
        if barrier:
            barrier.wait(timeout=70)
            print(name,"ready, available KiB",headroom(),flush=True)
        for i in indexes:
            if stop and stop.is_set():
                return
            require(time.monotonic()-start<1800, "lab time limit")
            free=re.search(r"MemAvailable:\s+(\d+)",Path("/proc/meminfo").read_text())
            require(free and int(free[1])>2600000, "memory limit")
            paired(out,private,ip,boxes,work,i)


def series(name):
    root=ROOT/"run"/name
    root.mkdir()
    done=Event()
    sync=Barrier(4)
    children={}
    def worker(i):
        try:
            lane(name+"-"+str(i),range(1+5*i,6+5*i),True,done,sync)
        except BaseException:
            done.set()
            sync.abort()
            raise
    try:
        require(headroom()>4500000,"insufficient headroom")
        h.start_gateway(root,children)
        require(not h.ready(),"use a dedicated, empty gateway")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(worker,range(4)))
    finally:
        for child in children.values():
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=15)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("--pilot",action="store_true")
    args=p.parse_args()
    require(Path(os.environ["KIT"]).resolve()==ROOT and re.fullmatch(r"p[0-9]{3,6}",args.name),
            "Use the dedicated lab and a new batch name")
    os.umask(0o077)
    if args.pilot:
        lane(args.name,[0])
    else:
        series(args.name)
