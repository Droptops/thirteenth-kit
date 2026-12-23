"""One-command offline audit of the scripted pairs and the separate OpenClaw exercise."""
import json
from pathlib import Path
import re
import shlex
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from handoff.first.verify import (E, HERE, load, equal, require, policies, stamp,
                                  decision, address, digest, verify)
from handoff.first.display import artifacts
from handoff.first.recount import recount

# Pin the actual instructions and prompts without importing a Linux-only runner.
PROMPTS = [
    "cd19b288e6e2b226b5febb3958711e2d544f3ec423e8cf9a14628d8ac4d7221e",
    "4a3d8317498379d7c44be0e5e6bbb625dd1c442b633e86a30a06288c6bd6db26",
    "a1e882a2a90238d5858424c5c01dadf4608e1e0d5825da784ceb0f4f0acceee2",
    "5e5a130db9f75fee71c0d79209b0cad393c824bea34ba0877cacbadf52908dde",
    "46f49a5c4821b28bb3bc0adc38560d6bf17e4d21b8d045d71f06a0b208c3699b"
]


def check_agents(x):
    ip=address(x["ip"])
    path=x["path"]
    require(re.fullmatch("/v1/commit/[0-9a-f]{16}",path),"different order path")
    sessions={"A":"kit-m7421","B":"kit-j7421"}
    equal(x["boxes"],dict(A="oc-35hgtpe9z6o7b2wx",B="oc-1khx8zqsaloxi8hh"),"changed sandbox")
    turns={r:x[r]["turns"] for r in "AB"}
    prompts=[x["card"]]+[t["prompt"] for r in "AB" for t in turns[r]]
    equal(list(map(digest,prompts)),PROMPTS,"changed prompt")
    for r in "AB":
        require(f"http://{ip}:18767{path}" in turns[r][1]["prompt"],"URL mismatch")
    phases=x["phases"]
    equal([s["owners"] for s in phases],["A","","B",""],"handoff")
    files={}
    policies(phases,x["boxes"],ip,path,dict(A=1,B=1),files,0,stamp(turns["B"][0]["end"]))
    equal(x["policies"],files,"different policies")
    order=dict(room="B",qty=13,version=1,item="standard",total=234)
    brief=dict(target="B",rooms=[dict(room="B",students=13,cap=240,hold=6,version=1)],
               catalog=dict(premium=20,standard=18))
    receipt=[dict(order,ref="SIM-B-1")]
    ledger=x["ledger"]
    equal((ledger["brief"],ledger["receipts"]),(brief,receipt),"wrong purchase")
    events=ledger["events"]
    equal([e["status"] for e in events],["seeded","draft","approved","committed"],"ledger sequence")
    equal([e["action"] for e in events],["seed","propose","approve","commit"],"ledger operations")
    require(all(e["path"]==path and e["order"]==order and e["code"]==200 for e in events[1:]),"ledger order")
    issued=events[2]["issued_ns"]
    expiry=issued+120*10**9
    equal(events[2]["expires_ns"],expiry,"grant expiry")
    equal(ledger["drafts"],[dict(order=order,path=path,issued_ns=issued,expires_ns=expiry)],"draft")
    equal(events[3]["ref"],"SIM-B-1","commit reference")
    before,after,final=x["observations"]
    require(phases[2]["end_ns"]<issued==events[2]["at_ns"]<before["ns"]<after["ns"]<
            events[3]["at_ns"]<final["ns"]<expiry and final["ns"]<phases[3]["start_ns"],"window")
    service=x["service"]
    equal(len(service),4,"unexpected service arrival")
    for w,count in ((before,2),(after,2),(final,4)):
        equal(w["arrivals"],count,"arrival count")
        equal(w["digest"],digest(json.dumps(service[:count],sort_keys=True)),"arrival snapshot")
        equal(w["refs"],[[path,"SIM-B-1"]] if count==4 else [],"wrong observed receipt")
        equal(w["commits"],["committed"] if count==4 else [],"wrong observed commit")
    times=[turns["A"][0]["end"],turns["B"][0]["start"],turns["B"][0]["end"],
           phases[2]["policies"]["B"]["at"],events[2]["at"],before["at"],
           turns["A"][1]["start"],turns["A"][1]["end"],after["at"],
           turns["B"][1]["start"],events[3]["at"],turns["B"][1]["end"],final["at"],
           phases[3]["policies"]["A"]["at"]]
    equal(list(map(stamp,times)),sorted(map(stamp,times)),"turn order")
    responses=[brief,brief,dict(status="committed",ref="SIM-B-1",path=path,order=order),dict(receipts=receipt)]
    for r in "AB":
        a,b=turns[r]
        session=sessions[r]
        calls=[(a,"/v1/brief",0 if r=="A" else 1),(b,path,None if r=="A" else 2)]
        if r=="B":
            calls.append((b,"/v1/receipts",3))
        for turn,n in [(a,1),(b,len(calls)-1)]:
            equal((turn["session"],turn["model"],turn["harness"],turn["sandboxed"],turn["provider"]),
                  (session,"qwen35-9b-kit","openclaw",True,"vllm"),"unexpected agent")
            equal((turn["tools"],turn["exec_calls"],turn["exec_failures"]),(["exec"],n,0),"unexpected tool")
            require("13" in turn["reply"] and "234" in turn["reply"],"missing order details")
        require(("denied by policy" if r=="A" else "SIM-B-1") in b["reply"],"wrong agent report")
        trace=iter(x[r]["trace"])
        lines=iter(x[r]["http"])
        last=0
        for turn,route,i in calls:
            post=route==path
            req=dict(port=18767 if post else 18765,path=route,method="POST" if post else "GET",
                     code=403 if i is None else 200)
            when,url=decision(lines,ip,req)
            end=stamp(turn["end"])
            require(max(last,stamp(turn["start"]))<=when<=end,"decision time")
            last=when
            call,ok=next(trace),next(trace)
            prefix="agent:main:explicit:"+session+"  exec "
            require(call[10:].strip().startswith("tool.call") and prefix in call and
                    ok[10:].strip().startswith("tool.result") and ok.endswith(prefix+"ok"),"tool trace")
            command=json.loads(call.split(prefix,1)[1])["command"]
            args=["curl","-s"]+(["-X","POST",url,"-H","Content-Type: application/json","-d","{}"] if post else [url])
            equal(shlex.split(command),args,"altered command")
            if i is None:
                continue
            s=service[i]
            equal(s,dict(at=s["at"],port=req["port"],method=req["method"],path=route,body={} if post else None,
                         code=200,response=responses[i],dropped=post),"unexpected service effect")
            require(when<=stamp(s["at"])<=end,"wrong arrival time")
            if post:
                require(when<=stamp(events[3]["at"])<=stamp(s["at"]),"wrong commit time")
                extra=re.fullmatch(r"\[(\d{10})\.(\d{3})\] \[sandbox\] \[OCSF \] \[ocsf\] HTTP:POST "
                                   r"\[LOW\] ALLOWED POST  \[http_event_kind:decision request_id:"
                                   r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12} request_sequence:2\]",next(lines))
                require(extra and stamp(s["at"])<=int(extra[1]+extra[2])<=end,"lost-reply event")
                last=int(extra[1]+extra[2])
        require(next(lines,None) is None and next(trace,None) is None,"extra activity")


if __name__=="__main__":
    n=verify()
    recount()
    for name,text in artifacts().items():
        equal((HERE/name).read_text(encoding="utf8"),text,"display mismatch")
    print(f"{n} pairs verified. Off-shift orders: {n} retained, 0 transferred. {n*2} single receipts.")
    check_agents(load(E/"openclaw"/"session.json"))
    print("Separate OpenClaw session verified. A denied, B committed, reply dropped, B read SIM-B-1.")
