"""Two fresh OpenClaw sessions per arm, only inside the dedicated synthetic shop lab."""
from contextlib import contextmanager, ExitStack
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
    # Serialize every OpenClaw CLI call including session export. OpenClaw runs
    # SQLite maintenance on close. Sandbox changes use the same inventory lock.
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
            with inventory(root):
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
            with inventory(root):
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


def remaining(i):
    # z82 captured slot 002. Slot 006 stopped between decisions.
    return [1] if i in (1,3) else [0,1]


def resume_lane(root,number,ip,indexes):
    out=root/str(number)
    private=root/("private-"+str(number))
    start=time.monotonic()
    try:
        for i in indexes:
            old,note,modes,qty,hold=assignment(i)
            seed=private/f"seed-{i}.sqlite"
            if i in (1,3):
                original=ROOT/"run"/"z82"/("private-"+str(number))/seed.name
                base=Ledger(shutil.copyfile(original,seed))
                draft,=base.state()["drafts"]
                require(draft["issued_ns"] is None and draft["order"]["qty"]==qty,"wrong saved draft")
                require(draft["path"]=={1:"/v1/commit/1d61cf19d0fc1163",3:"/v1/commit/d4bbee67b5b81064"}[i],
                        "unknown prior draft")
            else:
                base=Ledger(seed)
                require(base.seed([dict(room="B",students=qty,cap=18*qty+hold,hold=hold)],"B")[0]==200,"seed")
                code,draft=base.propose(dict(room="B",qty=qty,item="standard",version=1))
                require(code==200,"prepare")
            for j in remaining(i):
                require(not (root/"stop").exists(),"stopping")
                require(time.monotonic()-start<5100,"time budget")
                arm(root,out,private,ip,i,j,base,draft,modes[j])
    except BaseException:
        (root/"stop").touch()
        raise


def run(name):
    from concurrent.futures import ProcessPoolExecutor,as_completed
    started=time.monotonic()
    require(headroom()>4400000,"insufficient lab memory")
    root=ROOT/"run"/name
    root.mkdir()
    children={}
    try:
        h.start_gateway(root,children)
        require(not h.ready(),"dedicated lab only")
        with ExitStack() as stack:
            shops={}
            for k in (1,0):
                out=root/str(k)
                private=root/("private-"+str(k))
                out.mkdir()
                private.mkdir()
                ip,_=stack.enter_context(h.lab(out,private,shared=True))
                require(ip==("172.17.0.3","172.17.0.2")[k],"original pair address required")
                shops[k]=ip
            with ProcessPoolExecutor(max_workers=2) as pool:
                futures=[]
                for k in (0,1):
                    indexes=[i for i in range(1,21) if ((i-1)//2)%2==k]
                    if k==1:
                        indexes.append(21)
                    futures.append(pool.submit(resume_lane,root,k,shops[k],indexes))
                for f in as_completed(futures):
                    f.result()
        require(not h.ready(),"check lab cleanup")
        require(time.monotonic()-started<5100 and not (root/"stop").exists(),"stopped or over time budget")
        files=sorted(p.name for p in root.glob("[01]/*.json"))
        require(files==[f"{j:03}.json" for j in range(3,44) if j!=6],"incomplete captures")
        print("COMPLETE",name,utc(),flush=True)
    finally:
        for child in children.values():
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=15)


if __name__=="__main__":
    require(Path(os.environ["KIT"]).resolve()==ROOT and re.fullmatch(r"z[0-9]{2}",sys.argv[1]),"dedicated lab")
    os.umask(0o077)
    run(sys.argv[1])
