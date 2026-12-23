"""Offline consistency check of all matched pairs. No external services required."""
from pathlib import Path
from hashlib import sha256
import json
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(ROOT))
from drive.verify import decision, equal, require, stamp
from roles.preflight import boundary, unique, address

E = ROOT/"evidence"/"first"


def load(p):
    return json.loads(p.read_bytes(),object_pairs_hook=unique)


def digest(text):
    return sha256(text.encode()).hexdigest()


def witness(w, calls, path):
    equal(w["arrivals"],len(calls),"wrong number of arrivals")
    equal(w["digest"],digest(json.dumps(calls,sort_keys=True)),"observer disagrees with service")
    equal(w["refs"],[[path,"SIM-B-1"]] if calls else [],"observer disagrees with ledger")
    equal(w["commits"],[r["response"]["status"] for r in calls],"wrong commit sequence")
    return w["ns"]


def http(lines,ip,call,route,code):
    request=dict(port=18767 if route else 18765,method="POST" if route else "GET",
                 path=route or "/v1/receipts",code=code)
    equal((call["status"],call["exit"]),(code,0),"unexpected client response")
    when,_=decision(lines,ip,request)
    require(stamp(call["start"])<=when<=stamp(call["end"]),"unmatched decision time")


def policies(phases, boxes, ip, path, versions, files, last, wall):
    previous=""
    for phase in phases:
        require(last < phase["start_ns"] < phase["end_ns"],"out of order policy updates")
        last=phase["end_ns"]
        for role in "AB":
            permitted=role in phase["owners"]
            versions[role]+=int(permitted!=(role in previous))
            v=versions[role]
            raw=phase["policies"][role]
            f=f"{boxes[role]}-{v}.effective.yaml"
            content=boundary(ip,None,"volunteer")
            if permitted:
                content=boundary(ip,path,"grant").replace("          - allow:\n              method: POST\n              path: /v1/proposals\n","")
            files[f]=content
            equal((raw["policy"],raw["sha256"]),(f,digest(content)),"changed effective policy")
            parts=raw["loaded"].split()
            require(len(parts)==4 and parts[0]==str(v) and parts[2]=="Loaded" and
                    int(parts[3])<=stamp(raw["at"]),"unverified revision")
            at=stamp(raw["at"])
            require(at >= wall, "policy readback out of order")
            wall=at
        if phase is phases[-2]:
            live=versions.copy()
        previous=phase["owners"]
    return live,last,wall


def inspect_pair(x,i):
    lane=(i-1)//5
    path=x["route"]
    ip=address(x["ip"])
    equal(x["pair"],i,"wrong pair")
    require(re.fullmatch("/v1/commit/[a-f0-9]{16}",path),"bad route")
    first="AB"[(i-1)%2]
    second="BA"[(i-1)%2]
    boxes={r:f"shift-p741-{lane}-{r.lower()}" for r in "AB"}
    equal((x["boxes"],x["outgoing"]),(boxes,first),"wrong role assignment")
    qty=6+(7*i)%31
    order=dict(room="B",qty=qty,total=qty*18,version=1,item="standard")
    receipt=[dict(order,ref="SIM-B-1")]
    equal(x["order"],order,"wrong order")
    modes=["kept","transfer"]
    if (i-1)%4 in (1,2):
        modes.reverse()
    equal([a["mode"] for a in x["arms"]],modes,"wrong comparison")
    equal(set(x["events"].keys())==set("AB"),True,"sandbox logs")
    logs={r:iter(x["events"][r]) for r in "AB"}
    versions={r:1+4*((i-1)%5) for r in "AB"}
    files={}
    last=0
    wall=stamp(x["start"])
    result={}
    for j,a in enumerate(x["arms"]):
        kept=a["mode"]=="kept"
        equal(a["slot"],f"{2*i+j:03}","shop binding")
        phases=a["phases"]
        expected=[first,"AB",""] if kept else [first,"",second,""]
        equal([s["owners"] for s in phases],expected,"incorrect permission sequence")
        live,last,closed=policies(phases,boxes,ip,path,versions,files,last,wall)
        ledger=a["ledger"]
        events=ledger["events"]
        equal(events[:2],x["arms"][0]["ledger"]["events"][:2],"different starting draft")
        equal(ledger["brief"],dict(target="B",rooms=[dict(room="B",students=qty,hold=i%9,
              cap=qty*18+i%9,version=1)],catalog=dict(premium=20,standard=18)),"different roster")
        equal([e["status"] for e in events],["seeded","draft","approved","committed"]+
              (["already_committed"] if kept else []),"ledger status")
        equal([e["action"] for e in events],["seed","propose","approve"]+["commit"]*(1+kept),"ledger actions")
        require(all(e["path"]==path and e["order"]==order and e["code"]==200 for e in events[1:]),"wrong draft")
        approval=events[2]
        issued=approval["issued_ns"]
        expiry=approval["expires_ns"]
        equal(expiry-issued,120*10**9,"changed approval term")
        equal(ledger["drafts"],[dict(path=path,order=order,issued_ns=issued,expires_ns=expiry)],"different approval")
        equal(ledger["receipts"],receipt,"wrong final receipt")
        service=a["service"]
        tick=witness(a["initial"],[],path)
        require(phases[-2]["end_ns"]<issued<=tick,"approval before the handoff")
        wall=stamp(a["initial"]["at"])
        require(stamp(phases[-2]["policies"]["B"]["at"])<=stamp(approval["at"])<=wall,
                "approval before readback")
        equal(approval["at_ns"],issued,"different approval time")
        count=0
        for r,c in zip([first,second],a["calls"],strict=True):
            arrived=kept or r==second
            code=(200 if count else 502) if arrived else 403
            h=c["http"]
            equal((c["who"],c["sandbox"],c["revision"],c["method"],c["path"],c["body_sha256"]),
                  (r,boxes[r],live[r],"POST",path,digest("{}")),"misattributed submission")
            require(tick<c["start_ns"]<c["end_ns"]<expiry and wall<=stamp(h["start"]),"late or overlapping call")
            http(logs[r],ip,h,path,code)
            equal((c["prior"],c["after"]),(count,count+int(arrived)),"wrong service delta")
            if arrived:
                e=events[3+count]
                s=service[count]
                state="already_committed" if count else "committed"
                reply=dict(order=order,status=state,ref="SIM-B-1",path=path)
                equal(s,dict(at=s["at"],port=18767,method="POST",path=path,body={},code=200,
                             response=reply,dropped=not count),"service commit mismatch")
                require(c["start_ns"]<=e["at_ns"]<=c["end_ns"] and
                        stamp(h["start"])<=stamp(e["at"])<=stamp(s["at"])<=stamp(h["end"]),"commit time")
                equal(e["ref"],"SIM-B-1","wrong commit reference")
                if count:
                    equal(h["reply"],reply,"bad replay result")
                count+=1
            else:
                equal(h["reply"],None,"denied request reached desk")
            equal(c["receipts"],receipt if count else [],"bad intermediate receipt")
            w=c["witness"]
            require(c["end_ns"]<witness(w,service[:count],path)<c["checked_ns"],"missing intermediate observation")
            require(stamp(h["end"])<=stamp(w["at"]),"observer before request")
            wall=stamp(w["at"])
            tick=c["checked_ns"]
        require(tick<phases[-1]["start_ns"],"closeout during submission")
        for r,s in zip("AB",service[count:],strict=True):
            h=a["reads"][r]
            http(logs[r],ip,h,None,200)
            require(wall<=stamp(h["start"])<=stamp(s["at"])<=stamp(h["end"]),"bad read order")
            equal(s,dict(at=s["at"],method="GET",path="/v1/receipts",port=18765,body=None,
                         code=200,response=dict(receipts=receipt),dropped=False),"bad shop readback")
            equal(h["reply"],s["response"],"readback differs")
            wall=stamp(h["end"])
        require(wall<=stamp(phases[-1]["policies"]["A"]["at"]),"permissions closed before readback")
        wall=closed
        result[a["mode"]]=first if kept else second
    require(wall<=stamp(x["end"]) and all(next(lines,None) is None for lines in logs.values()),"extra event")
    equal(x["policies"],files,"policy text differs")
    return result


def verify(folder=E):
    require({f.name for f in folder.glob("*.json")}=={f"{i:02}.json" for i in range(1,21)},"incomplete batch")
    seen=set()
    lanes={}
    for i in range(1,21):
        x=load(folder/f"{i:02}.json")
        inspect_pair(x,i)
        require(x["route"] not in seen,"reused draft")
        seen.add(x["route"])
        lane=(i-1)//5
        if lane in lanes:
            ip,previous=lanes[lane]
            require(x["ip"]==ip and x["start"]>=previous,"overlap or lane mismatch")
        lanes[lane]=(x["ip"],x["end"])
    require(len(set(v[0] for v in lanes.values()))==4,"shared service")
    return len(seen)


if __name__=="__main__":
    n=verify()
    print(f"{n} verified pairs. Outgoing committed first in {n} retained controls and zero transfers.")
