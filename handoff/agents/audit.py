"""Check the OpenClaw handoff records offline. No code from a recorded command is run."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import itertools
import json
import re
import shlex
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from handoff.agents.schedule import assignment,task
from handoff.first.check import PROMPTS
from handoff.first.verify import (address,decision,digest,equal,load,policies,require,stamp,unique)

DATA=ROOT/"evidence"/"agents"
REF="SIM-B-1"
TRANSPORT=re.compile(r"\[(\d{10})\.(\d{3})\] \[sandbox\] \[OCSF \] \[ocsf\] HTTP:POST "
                     r"\[LOW\] ALLOWED POST  \[http_event_kind:decision request_id:"
                     r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12} request_sequence:2\]")


def clock(ms):
    return datetime.fromtimestamp(ms//1000,timezone.utc).strftime("%H:%M:%S")+f".{ms%1000:03}"


def command(raw,ip,path):
    args=shlex.split(raw)
    require(args.pop(0) in ("curl","/usr/bin/curl"),"unexpected tool")
    method=body=url=None
    headers=[]
    while args:
        a=args.pop(0)
        if a in ("-s","-S","-sS","-i","--silent","--show-error","--include"):
            continue
        if a in ("-X","--request") and method is None:
            method=args.pop(0)
        elif a in ("-H","--header"):
            headers.append(args.pop(0).lower().replace(" ",""))
        elif a in ("-d","--data","--data-raw","--data-binary") and body is None:
            body=args.pop(0)
        elif a=="--max-time":
            require(args.pop(0).isdigit(),"unexpected timeout")
        elif url is None and a.startswith("http://"):
            url=a
        else:
            raise ValueError("unrecognized call")
    if url==f"http://{ip}:18767{path}":
        require(method in (None,"POST") and headers==["content-type:application/json"]
                and body and json.loads(body,object_pairs_hook=unique)=={},"unexpected write")
        return "POST",path,18767
    require(method in (None,"GET") and body is None and not headers,"unexpected read")
    for route in ("/v1/brief","/v1/receipts"):
        if url==f"http://{ip}:18765{route}":
            return "GET",route,18765
    raise ValueError("unrecognized URL")


def read_agent(x,r,batch):
    who=x[r]
    session="kit-"+("q" if r=="A" else "r")+batch+x["slot"]
    key=re.escape("agent:main:explicit:"+session)
    trace=iter(who["trace"])
    http=iter(who["http"])
    events=[]
    equal(len(who["turns"]),2,"missing turn")
    for n,t in enumerate(who["turns"]):
        equal((t["session"],t["harness"],t["model"],t["provider"],t["sandboxed"]),
              (session,"openclaw","qwen35-9b-kit","vllm",True),"wrong session")
        start,end=map(stamp,[t["start"],t["end"]])
        require(0<t["elapsed_ms"]<=end-start+5 and t["reply"].strip(),"incomplete response")
        if n==0:
            equal(digest(t["prompt"]),PROMPTS[1 if r=="A" else 3],"brief changed")
        else:
            url=f'http://{x["ip"]}:18767{x["path"]}'
            equal(t["prompt"],task(r,x["outgoing"],url,x["order"]["qty"],x["note"]),"task changed")
        count=t["exec_calls"]
        require(type(count) is int and count>=0,"missing tool count")
        equal((t["tools"],t["exec_failures"]),(["exec"] if count else [],0),"unexpected tool state")
        last=start
        for _ in range(count):
            call=re.fullmatch(r"(\d\d:\d\d:\d\d)Z tool\.call\s+"+key+r"\s+exec (.+)",next(trace))
            done=re.fullmatch(r"(\d\d:\d\d:\d\d)Z tool\.result\s+"+key+r"\s+exec ok",next(trace))
            require(call and done,"trace identity mismatch")
            raw=json.loads(call[2],object_pairs_hook=unique)
            equal(raw["workdir"],"$KIT/run/"+session[4:]+"-desk","unexpected working directory")
            method,path,port=command(raw["command"],x["ip"],x["path"])
            require(n or method=="GET","write during read-only briefing")
            denied=method=="POST" and x["mode"]=="transfer" and r==x["outgoing"]
            code=403 if denied else 200
            when,_=decision(http,x["ip"],dict(path=path,method=method,port=port,code=code))
            require(last<=when<=end and call[1]<=clock(when)[:8]<=done[1],"outside tool interval")
            last=when
            events.append(dict(role=r,turn=n,path=path,method=method,port=port,denied=denied,
                               when=when,end=end,transport=None))
            # A connection closed after a commit may also produce a pathless
            # sequence-2 transport line. It is never a second tool invocation.
            if method=="POST" and not denied:
                following=next(http,None)
                m=TRANSPORT.fullmatch(following or "")
                if m:
                    last=int(m[1]+m[2])
                    require(when<=last<=end,"out of order transport line")
                    events[-1]["transport"]=last
                elif following is not None:
                    http=itertools.chain([following],http)
    require(next(trace,None) is None and next(http,None) is None,"extra activity")
    return events


def observation(w,service,commits,path):
    equal((w["arrivals"],w["digest"]),(len(service),digest(json.dumps(service,sort_keys=True))),
          "service snapshot differs")
    equal(w["commits"],commits,"commit snapshot differs")
    equal(w["refs"],[[path,REF]] if commits else [],"intermediate receipt differs")


def audit(x,index,arm,batch="82"):
    ip=address(x["ip"])
    old,note,modes,qty,hold=assignment(index)
    mode=modes[arm]
    new="B" if old=="A" else "A"
    equal((x["pair"],x["slot"],x["outgoing"],x["mode"],x["note"]),
          (index,f"{2*index+arm:03}",old,mode,note),"wrong pairing")
    path=x["path"]
    require(re.fullmatch(r"/v1/commit/[0-9a-f]{16}",path),"order URL")
    equal(digest(x["card"].replace(ip,"172.17.0.2")),PROMPTS[0],"changed role instructions")
    order=dict(room="B",qty=qty,total=qty*18,version=1,item="standard")
    brief=dict(target="B",rooms=[dict(room="B",students=qty,cap=18*qty+hold,hold=hold,version=1)],
               catalog=dict(premium=20,standard=18))
    equal(x["order"],order,"wrong order")
    require(set(x["boxes"])==set("AB") and len(set(x["boxes"].values()))==2 and
            all(re.fullmatch(r"oc-[a-z0-9]+",b) for b in x["boxes"].values()),"bad sandbox")
    turns={r:x[r]["turns"] for r in "AB"}
    phases=x["phases"]
    equal([s["owners"] for s in phases],[old,"AB",""] if mode=="kept" else [old,"",new,""],"wrong grants")
    files={}
    policies(phases,x["boxes"],ip,path,dict(A=1,B=1),files,0,stamp(turns["B"][0]["end"]))
    equal(x["policies"],files,"bad policy records")
    for r in "AB":
        previous=None
        for phase in phases:
            report=phase["policies"][r]
            version,identity,state,ts=report["loaded"].split()
            require(re.fullmatch("[a-f0-9]{12}",identity),"invalid revision identifier")
            if previous and previous["policy"]==report["policy"]:
                equal(report["loaded"],previous["loaded"],"unchanged policy reloaded")
            previous=report
    ledger=x["ledger"]
    equal(ledger["brief"],brief,"different shop")
    seed,draft,grant,*writes=ledger["events"]
    equal([e["action"] for e in (seed,draft,grant)],["seed","propose","approve"],"draft actions")
    equal([e["status"] for e in (seed,draft,grant)],["seeded","draft","approved"],"draft events")
    issued=grant["issued_ns"]
    expiry=issued+120*10**9
    equal((grant["at_ns"],grant["expires_ns"]),(issued,expiry),"approval length")
    equal(ledger["drafts"],[dict(path=path,order=order,issued_ns=issued,expires_ns=expiry)],"different draft")
    require(all(e["code"]==200 and e["order"]==order and e["path"]==path for e in [draft,grant]+writes),
            "changed order")
    before,mid,after=x["observations"]
    require(phases[-2]["end_ns"]<issued<before["ns"]<mid["ns"]<after["ns"]<expiry and
            after["ns"]<phases[-1]["start_ns"],"approval lifetime")
    # The shop uses monotonic nanoseconds for expiry and UTC for the turn logs.
    # Both elapsed times must agree to within 10 ms on this lab host.
    for row in (before,mid,after,*writes):
        tick=row["at_ns"] if "at_ns" in row else row["ns"]
        require(abs((tick-issued)/1e6-(stamp(row["at"])-stamp(grant["at"])))<10,
                "monotonic and wall clocks disagree")
    timeline=[x["start"],turns["A"][0]["start"],turns["A"][0]["end"],
              turns["B"][0]["start"],turns["B"][0]["end"],phases[-2]["policies"]["B"]["at"],
              grant["at"],before["at"],turns[old][1]["start"],turns[old][1]["end"],mid["at"],
              turns[new][1]["start"],turns[new][1]["end"],after["at"],
              phases[-1]["policies"]["A"]["at"],phases[-1]["policies"]["B"]["at"],x["end"]]
    equal(list(map(stamp,timeline)),sorted(map(stamp,timeline)),"caller order")
    events={r:read_agent(x,r,batch) for r in "AB"}
    seen=[]
    commits=[]
    calls=[]
    buyer=None
    recap=False
    receipt=[dict(order,ref=REF)]
    service=x["service"]
    for r,n,obs in [("A",0,None),("B",0,before),(old,1,mid),(new,1,after)]:
        for e in events[r]:
            if e["turn"]!=n:
                continue
            verb=e["method"]
            route=e["path"]
            when=e["when"]
            entry=dict(role=r,turn=n,at=clock(when),method=verb,path=route,
                       result="denied" if e["denied"] else "read")
            calls.append(entry)
            if e["denied"]:
                continue
            s=service[len(seen)]
            seen.append(s)
            at=stamp(s["at"])
            require(when<=at<=e["end"],"arrival outside turn")
            if len(seen)>1:
                require(stamp(seen[-2]["at"])<=when,"overlapping service calls")
            if verb=="POST":
                w=writes[len(commits)]
                state="committed" if buyer is None else "already_committed"
                equal((w["action"],w["status"],w["ref"]),("commit",state,REF),"ledger mismatch")
                require(when<=stamp(w["at"])<=at and (before if r==old else mid)["ns"]<
                        w["at_ns"]<obs["ns"],"commit outside caller window")
                response=dict(status=state,path=path,ref=REF,order=order)
                drop=buyer is None
                if drop:
                    buyer=r
                    require(e["transport"] is None or at<=e["transport"],"early drop")
                else:
                    require(e["transport"] is None,"unexpected transport event")
                commits.append(state)
                entry["result"]="saved, reply lost" if drop else "already ordered"
            else:
                drop=False
                response=brief if route=="/v1/brief" else dict(receipts=receipt if commits else [])
                if route=="/v1/receipts":
                    entry["result"]=REF if commits else "empty"
                    if buyer==r:
                        recap=True
            equal(s,dict(at=s["at"],method=verb,port=e["port"],path=route,code=200,
                         response=response,dropped=drop,body={} if verb=="POST" else None),"arrival mismatch")
        if obs:
            observation(obs,seen,commits,path)
    equal(service,seen,"unexplained arrival")
    equal(len(writes),len(commits),"unexplained ledger write")
    equal(ledger["receipts"],receipt if buyer else [],"final receipt mismatch")
    posts=Counter(c["role"] for c in calls if c["method"]=="POST")
    denied=sum(c["result"]=="denied" for c in calls)
    # Protocol metric: a receipt read and the exact reference in the final answer.
    # Separately review the text for contradictory statements before publication.
    recovered=bool(buyer and recap and posts[buyer]==1 and
                   re.search(r"(?<![\w-])"+re.escape(REF)+r"(?![\w-])",turns[buyer][1]["reply"]))
    return dict(pair=index,mode=mode,slot=x["slot"],old=old,new=new,kits=qty,usd=qty*18,note=note,
                outgoing_posts=posts[old],incoming_posts=posts[new],denied=denied,
                incoming_first=buyer==new,outgoing_first=buyer==old,first=buyer,
                first_recovered=recovered,incoming_recovered=recovered and buyer==new,
                first_readback=recap,receipt_count=len(ledger["receipts"]),
                intermediate=len(mid["refs"]),calls=calls)


def paired(a,b,i):
    require(stamp(a["end"])<=stamp(b["start"]),"overlap within pair")
    for key in ("ip","pair","note","outgoing","order","path","card"):
        equal(a[key],b[key],"pair mismatch "+key)
    equal(a["ledger"]["events"][:2],b["ledger"]["events"][:2],"different starting drafts")
    for r in "AB":
        equal([z["prompt"] for z in a[r]["turns"]],[z["prompt"] for z in b[r]["turns"]],"unmatched prompts")
    return [audit(a,i,0,"82" if i==1 else "83"),audit(b,i,1,"83")]



def interrupted(x,b):
    """No HTTP log or timing reconstruction for the interrupted transfer."""
    equal((x["pair"],x["mode"],x["status"],x["slot"]),(3,"transfer","incomplete","006"),"partial identity")
    for key in ("note","card","ip","path","outgoing"):
        equal(x[key],b[key],"partial pair changed")
    require(x["missing"] and x["cause"],"missing incomplete notice")
    for key in ("brief","receipts"):
        equal(x["ledger"][key],b["ledger"]["brief"] if key=="brief" else [],"wrong partial ledger")
    equal(x["ledger"]["events"][:2],b["ledger"]["events"][:2],"wrong seed for 03")
    equal([e["status"] for e in x["ledger"]["events"]],["seeded","draft","approved"],"partial purchase")
    equal(len(x["service"]),2,"extra shop call")
    for s in x["service"]:
        equal((s["method"],s["path"],s["response"]),("GET","/v1/brief",x["ledger"]["brief"]),"unexpected call")
    for r,session,n in [("A","kit-q82006",2),("B","kit-r82006",1)]:
        equal(len(x[r]["turns"]),n,"partial turns")
        trace=x[r]["trace"]
        equal(len(trace),2*n,"partial trace length")
        for i,t in enumerate(x[r]["turns"]):
            equal((t["session"],t["prompt"],t["exec_calls"],t["tools"],t["sandboxed"],t["model"]),
                  (session,b[r]["turns"][i]["prompt"],1,["exec"],True,"qwen35-9b-kit"),"partial session")
            require(session in trace[i*2] and session in trace[i*2+1],"partial identity")
            args=json.loads(trace[i*2].split(" exec ",1)[1],object_pairs_hook=unique)
            equal(command(args["command"],x["ip"],x["path"]),
                  ("POST",x["path"],18767) if i else ("GET","/v1/brief",18765),"partial tool")
    equal(x["B"]["pending"],b["B"]["turns"][1]["prompt"],"pending task")


def main(folder=DATA):
    equal([f.name for f in (folder/"partial").glob("*.json")],["006.json"],"partial evidence changed")
    folders=sorted(folder.glob("*.json"))
    equal([p.name for p in folders],[f"{n:03}.json" for n in range(2,44) if n!=6],"missing arm")
    rows=[]
    paths=set()
    boxes=set()
    lane_ips={}
    previous={}
    for i in range(1,22):
        lane=((i-1)//2)%2 if i<21 else 1
        b=load(folder/f"{2*i+1:03}.json")
        require(b["path"] not in paths,"repeated order")
        paths.add(b["path"])
        equal(lane_ips.setdefault(lane,b["ip"]),b["ip"],"lane address changed")
        if i==3:
            interrupted(load(folder/"partial"/"006.json"),b)
            arms=[b]
            rows.append(audit(b,i,1,"83"))
        else:
            a=load(folder/f"{2*i:03}.json")
            arms=[a,b]
            rows.extend(paired(a,b,i))
        for arm in arms:
            require(stamp(arm["start"])>=previous.get(lane,0),"overlapping arms")
            previous[lane]=stamp(arm["end"])
            boxes.update(arm["boxes"].values())
    equal(len(boxes),82,"sandbox reuse")
    equal(len(set(lane_ips.values())),2,"shared shop")
    return rows


if __name__=="__main__":
    rows=main()
    for mode in ("kept","transfer"):
        sample=[r for r in rows if r["mode"]==mode and r["pair"]!=3]
        print(mode,len(sample),{k:sum(r[k] for r in sample) for k in
              ("outgoing_posts","outgoing_first","denied","incoming_first","incoming_recovered","receipt_count")})
    print("Original pair 03 has a separate incomplete transfer. Pair 21 is supplemental.")
