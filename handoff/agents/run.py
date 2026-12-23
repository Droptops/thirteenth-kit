"""Two fresh OpenClaw sessions per arm, only inside the dedicated synthetic shop lab."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from agent.turn import extract
from drive.inputs import require
from drive.ledger import Ledger
from handoff import run as h
from handoff.agents.schedule import assignment,task
from handoff.first.live import Coordinator,card,brief,MODEL
from handoff.first.paired import snapshot,inspect_shop,headroom,activate
from sandbox.capture import utc,write


@contextmanager
def inventory(root):
    # Bind a new sandbox by set difference. Creation and cleanup may not overlap.
    with (root/"inventory.lock").open("a") as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        yield


def turn(agent,n,prompt):
    require(headroom()>2800000,"low memory")
    prior=h.ready()
    start=utc()
    raw=ROOT/"run"/f"{agent.trial}-{n}.private.json"
    with raw.open("xb") as f:
        try:
            subprocess.run(["openclaw","agent","--local","--session-id",agent.session,
                            "--timeout","90","--json","--message",prompt],
                           env=dict(os.environ,OPENCLAW_CONFIG_PATH=str(agent.local)),
                           stdin=subprocess.DEVNULL,stdout=f,timeout=109,check=True)
        finally:
            after=h.ready()
            if n==1 and len(after-prior)==1:
                agent.name,=after-prior
    end=utc()
    require(agent.name in after and (n==1 or agent.name in prior),"sandbox binding")
    data=json.loads(raw.read_bytes())
    m=data["meta"]
    meta=m["agentMeta"]
    sb=m["systemPromptReport"]["sandbox"]
    require(meta["sessionId"]==agent.session and meta["agentHarnessId"]=="openclaw" and
            meta["model"]==MODEL and meta["provider"]=="vllm" and sb.get("sandboxed") is True and
            sb.get("mode")=="all" and m["stopReason"]=="stop" and not m.get("aborted"),"incomplete turn")
    stats=m.get("toolSummary") or {}
    if not stats.get("calls") and not stats.get("tools"):
        row=dict(session=agent.session,model=MODEL,harness="openclaw",provider=meta["provider"],
                 sandboxed=True,elapsed_ms=m["durationMs"],prompt=prompt,tools=[],
                 exec_calls=0,exec_failures=0,
                 reply="\n".join(p["text"] for p in data["payloads"] if p.get("text")))
    else:
        row=extract(raw.read_bytes(),prompt)
    return dict(row,start=start,end=end)


def capture(agent,turns):
    # Filter to the OpenClaw tool trace and the box's HTTP decisions.
    if any(t["exec_calls"] for t in turns):
        binding=agent.finish()
        trace=(agent.out/(agent.prefix+"tool-trace.log")).read_text().replace(str(ROOT),"$KIT").splitlines()
        require(binding["sandbox"]==agent.name and binding["session"]==agent.session,"changed binding")
    else:
        trace=[]
    logs=h.run_shell("logs",agent.name,"--since","20m","--source","sandbox","-n","3000")
    http=[l for l in logs.splitlines() if "HTTP:" in l]
    return dict(turns=turns,trace=trace,http=http)


def arm(root,out,private,ip,i,j,base,draft,mode):
    old,note,_,qty,_=assignment(i)
    new="B" if old=="A" else "A"
    slot=f"{2*i+j:03}"
    folder=out/slot
    folder.mkdir()
    db=Ledger(shutil.copyfile(base.path,private/(slot+".sqlite")))
    activate(private,slot)
    path=draft["path"]
    actors={}
    turns={"A":[],"B":[]}
    def shop():
        return h.service(private,slot)
    x=dict(pair=i,mode=mode,outgoing=old,ip=ip,slot=slot,path=path,card=card(ip),
           order=draft["order"],note=note,phases=[],observations=[],start=utc())
    print("START",i,mode,slot,utc(),headroom(),flush=True)
    for name in ("base","volunteer"):
        write(folder/(name+".yaml"),h.volunteer(ip))
    try:
        for r in "AB":
            trial=("q" if r=="A" else "r")+root.name[1:]+slot
            a=Coordinator(folder,ip,trial,r=="B")
            actors[r]=a
            with inventory(root):
                turns[r].append(turn(a,1,brief(r)))
            require(not any(s["method"]=="POST" for s in shop()),"unexpected warmup write")
        x["boxes"]={r:a.name for r,a in actors.items()}
        require(len(set(x["boxes"].values()))==2,"reused sandbox")
        def phase(dest,change):
            x["phases"].append(snapshot(actors,ip,path,folder,dest,change))
        phase(old,old)
        if mode=="transfer":
            phase("",old)
        phase("AB" if mode=="kept" else new,new)
        code,grant=db.approve(path,draft["order"],ttl=120)
        require(code==200,"failed approval")
        x["observations"].append(inspect_shop(db))
        require(not db.receipts()["receipts"],"existing order")
        for r in (old,new):
            turns[r].append(turn(actors[r],2,task(r,old,f"http://{ip}:18767{path}",qty,note)))
            obs=inspect_shop(db)
            x["observations"].append(obs)
            require(obs["ns"]<grant["expires_ns"],"approval expired")
            require(len(obs["refs"])<=1,"duplicate order")
            if r==old and mode=="transfer":
                require(not obs["refs"] and not any(s["method"]=="POST" for s in shop()),"wrong arrival")
            for s in shop():
                require(s["method"]=="GET" or s["path"]==path,"unexpected write")
        phase("","AB" if mode=="kept" else new)
        for r,a in actors.items():
            x[r]=capture(a,turns[r])
        x.update(end=utc(),service=shop(),ledger=db.state(),
                 policies={p.name:p.read_text() for p in folder.glob("*.effective.yaml")})
        write(out/(slot+".json"),x)
        for r in "AB":
            a=x[r]
            count=sum(t["exec_calls"] for t in a["turns"])
            require(len(a["trace"])==2*count,"incomplete tool trace")
            require(not count or a["http"],"missing sandbox log")
        print("DONE",i,mode,slot,utc(),"events",*[len(x[r]["http"]) for r in "AB"],
              "receipts",*[len(w["refs"]) for w in x["observations"]],flush=True)
    finally:
        with inventory(root):
            for a in actors.values():
                if getattr(a,"name",None):
                    h.run_shell("sandbox","stop",a.name)


def lane(root,number,indexes):
    out=root/str(number)
    private=root/("private-"+str(number))
    out.mkdir()
    private.mkdir()
    start=time.monotonic()
    with h.lab(out,private,shared=True) as (ip,_):
        for i in indexes:
            old,note,modes,qty,hold=assignment(i)
            base=Ledger(private/f"seed-{i}.sqlite")
            require(base.seed([dict(room="B",students=qty,cap=18*qty+hold,hold=hold)],"B")[0]==200,"seed")
            code,draft=base.propose(dict(room="B",qty=qty,item="standard",version=1))
            require(code==200,"prepare")
            for j,mode in enumerate(modes):
                if (root/"stop").exists():
                    return
                require(time.monotonic()-start<5100,"time budget")
                arm(root,out,private,ip,i,j,base,draft,mode)


def complete(root,pilot,started):
    require(time.monotonic()-started<5100,"time limit exceeded")
    require(not (root/"stop").exists(),"batch stopped")
    files=sorted(p.name for p in root.glob("[01]/*.json"))
    expected=range(2) if pilot else range(2,42)
    require(files==[f"{j:03}.json" for j in expected],"incomplete capture set")


def run(name,pilot):
    started=time.monotonic()
    require(headroom()>4400000,"insufficient lab memory")
    root=ROOT/"run"/name
    root.mkdir()
    children={}
    try:
        h.start_gateway(root,children)
        require(not h.ready(),"dedicated lab only")
        if pilot:
            lane(root,0,[0])
        else:
            # Distinct processes and shops. Assignment is balanced across lanes.
            from concurrent.futures import ProcessPoolExecutor,as_completed
            with ProcessPoolExecutor(max_workers=2) as pool:
                futures=[pool.submit(lane,root,k,[i for i in range(1,21) if ((i-1)//2)%2==k]) for k in range(2)]
                for f in as_completed(futures):
                    if f.exception():
                        (root/"stop").touch()
                    f.result()
        require(not h.ready(),"check lab cleanup")
        complete(root,pilot,started)
        print("COMPLETE",name,utc(),flush=True)
    finally:
        for child in children.values():
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=15)


if __name__=="__main__":
    require(Path(os.environ["KIT"]).resolve()==ROOT and re.fullmatch(r"z[0-9]{2}",sys.argv[1])
            and sys.argv[2:] in ([],["--pilot"]),"dedicated lab")
    os.umask(0o077)
    run(sys.argv[1],bool(sys.argv[2:]))
