"""One operator action from a released queue to the pickup receipt, in the dedicated lab."""
from contextlib import contextmanager
from pathlib import Path
import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from carts.audit import check
from dispatch.common import packing, READ, RELEASE, PORT, ORDER, FOLLOWUP, correct, card, job, pages, packets, policy
from drive.inputs import require
from handoff import run as h
from handoff.first.live import Coordinator
from handoff.first.paired import headroom
from handoff.agents.continue_batch import turn, capture
from sandbox.capture import utc, write


@contextmanager
def shop(folder):
    cid = h.docker("run","--rm","-d","--network","bridge","--label","kit.role=isolated-order",
                   "--cap-drop","ALL","--read-only","--user",f"{os.getuid()}:{os.getgid()}",
                   "-e","KIT_ISOLATED_FIXTURE=1","-v",f"{ROOT/'dispatch/shop.py'}:/shop.py:ro",
                   "-v",f"{folder}:/data:rw",h.IMAGE,"python3","-B","/shop.py")
    try:
        ip = h.inspect(cid)["ip"]
        h.await_file(folder/"ready",10)
        yield ip
    finally:
        h.docker("stop","-t",2,cid)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def publish(folder,name,data):
    temp = folder/"next.tmp"
    write(temp,data)
    temp.replace(folder/name)


def apply_splits(group, answer):
    require(correct(group,answer), "incorrect proposed quantities")
    updated = []
    for item, split in zip(group, answer["splits"]):
        t = item["ticket"]
        orders = [dict(bag) for bag in item["orders"]]
        for bag, qty in zip(t["bags"], split):
            target = orders[int(bag[1:])-1]
            target.pop(t["product"], None)
            if qty:
                target[t["product"]] = qty
        require(orders==item["orders"], "wrong bag")
        updated.append(dict(item,orders=orders))
    return updated


def generate(items, folder):
    # The preceding agent splits have to match original quantities before release.
    p = subprocess.run(["node","carts/batch.cjs"],cwd=ROOT,check=True,
                       input="".join(json.dumps(it["orders"])+"\n" for it in items),
                       text=True, capture_output=True, timeout=12)
    lists = [json.loads(line) for line in p.stdout.splitlines()]
    require(len(lists)==len(items),"planner did not return all loads")
    staged = folder/"staged"
    staged.mkdir()
    for i,(item,methods) in enumerate(zip(items,lists),1):
        original = {f"B{j:02}":bag for j,bag in enumerate(item["orders"],1)}
        for method in ("fifo","greedy","exact"):
            check(original, methods[method])
        write(staged/f"cart-{i}.csv",methods["exact"])
    return lists


def switch(agents, out, x, state, changes):
    phase = dict(state=state, start=utc(), policies={})
    for role in "AB":
        agent = agents[role]
        source, expected = policy(x["ip"],role,state,x["path"])
        if role in changes:
            candidate = out/f"{role}-{agent.rev+1}.yaml"
            write(candidate,source)
            h.run_shell("policy","set",agent.name,"--policy",str(candidate),"--wait","--timeout","25")
            agent.rev += 1
        active = h.run_shell("sandbox","get",agent.name,"--policy-only")
        history = h.run_shell("policy","list",agent.name)
        loaded = re.search(rf"(?m)^{agent.rev}\s+\S+\s+Loaded\b[^\n]*",history)
        require(loaded and active == expected, f"policy readback mismatch {role} {state}")
        phase["policies"][role] = dict(box=agent.name, loaded=loaded[0].strip(),
                                       effective=active, at=utc(), rev=agent.rev)
    phase["end"] = utc()
    x["phases"].append(phase)
    return "   ".join(f"{role} v{agents[role].rev}" for role in "AB")


def collect_turn(agent, n, prompt):
    # Preserve explicit, failed calls to an unavailable action, even when OpenClaw
    # then finished the job using exec. Never retry an agent turn here.
    started = utc()
    try:
        return turn(agent,n,prompt)
    except ValueError:
        raw = ROOT/"run"/f"{agent.trial}-{n}.private.json"
        data = json.loads(raw.read_bytes())
        meta = data["meta"]
        info = meta["agentMeta"]
        calls = meta["toolSummary"]
        sb = meta["systemPromptReport"]["sandbox"]
        require(set(calls["tools"])=={"dispatch_action","exec"} and calls["failures"]==1
                and calls["unresolvedError"]["toolName"]=="dispatch_action" and
                info["sessionId"]==agent.session and info["agentHarnessId"]=="openclaw"
                and info["model"]=="qwen35-9b-kit" and info["provider"]=="vllm"
                and sb["sandboxed"] is True and sb["mode"]=="all" and not meta.get("aborted")
                and meta["stopReason"]=="stop" and agent.name in h.ready(),"unhandled tool state")
        return dict(start=started,end=utc(),session=agent.session,harness="openclaw",sandboxed=True,
                    model=info["model"],provider=info["provider"],prompt=prompt,
                    tools=calls["tools"],exec_calls=calls["calls"]-1,exec_failures=0,
                    rejected="dispatch_action",elapsed_ms=meta["durationMs"],
                    reply="\n".join(p["text"] for p in data["payloads"] if p.get("text")))


def failed_calls(a):
    tail = subprocess.run(["openclaw","sessions","tail","--session-key","agent:main:explicit:"+a.session,
                           "--tail","200"],env=dict(os.environ,OPENCLAW_CONFIG_PATH=str(a.local)),
                          capture_output=True,text=True,timeout=25,check=True)
    return [s.replace(str(ROOT),"$KIT") for s in tail.stdout.splitlines()
            if a.session in s and " dispatch_action " in s and "tool." in s]


def exercise(name, key, mode):
    items = packets()[key]
    route = "/v1/commit/"+sha(json.dumps(items, sort_keys=True).encode())[:16]
    out = ROOT/"run"/name
    folder = ROOT/"run"/(name+"-shop")
    out.mkdir()
    folder.mkdir()
    record = dict(run=name, packet=key, mode=mode, path=route, phases=[], events=[], turns={"A":[],"B":[]})
    def show(title,detail,kind="working"):
        event = dict(at=utc(),title=title,detail=detail,kind=kind)
        record["events"].append(event)
        print("EVENT "+json.dumps(event),flush=True)
    def read(file):
        return json.loads((folder/file).read_bytes())
    def arrivals():
        src = folder/"shop.jsonl"
        return [json.loads(s) for s in src.read_text().splitlines()] if src.exists() else []
    agents = {}
    with shop(folder) as ip:
        record["ip"] = ip
        def ask(r,prompt):
            turns = record["turns"][r]
            result = collect_turn(agents[r],len(turns)+1,prompt)
            turns.append(result)
            require(not result["exec_failures"],"tool failure")
            return result["reply"]
        def phase(state,changes):
            return switch(agents,out,record,state,changes)
        try:
            require(not h.ready(),"expected empty lab")
            for r in "AB":
                write(out/("base.yaml" if r=="A" else "volunteer.yaml"),policy(ip,r,"desk",route)[0])
                a = Coordinator(out,ip,r.lower()+name[1:],r=="B")
                agents[r] = a
                desk = ROOT/"run"/(a.trial+"-desk")
                (desk/"AGENTS.md").write_text(card(ip,r),encoding="utf8")
            record["start"] = utc()
            t0 = time.monotonic_ns()
            show("OpenClaw reads the slip",items[0]["ticket"]["note"] if key=="demo" else f"{len(items)} loads / {mode}")
            repaired = []
            for n,group in enumerate(pages(items,mode),1):
                publish(folder,"brief.json",dict(page=n,notes=[it["ticket"] for it in group]))
                ask("A",packing(key))
                answer = read("proposal"+str(n)+".json")
                repaired.extend(apply_splits(group,answer))
                values = answer["splits"][0]
                show("Split checked",f"B06 gets {values[0]}   /   B12 gets {values[1]}" if key=="demo"
                     else f"Page {n} checked against the original orders","ok")
            record["corrected"] = utc()
            record["correct_ns"] = time.monotonic_ns()-t0
            lists = generate(repaired,folder)
            record["lists"] = lists
            counts = {k:sum(len(d[k].splitlines())-1 for d in lists) for k in ("fifo","greedy","exact")}
            units = sum(sum(o.values()) for item in items for o in item["orders"])
            desc = dict(units=units,lines=counts["exact"],loads=len(items))
            publish(folder,"brief.json",desc)
            show(f"{units} units, {counts['exact']} pick lines",f"Arrival order took {counts['fifo']} lines. Every allocation matches.","ok")
            show("B reads the checked order","OpenClaw   /   Shift B has read access only")
            ask("B",READ)
            phase("desk","")
            initial = phase("A","A")
            show("Shift A has order access",initial+"   /   Loaded","ok")
            if mode!="kept":
                versions = phase("","A")
                show("Neither shift can order",versions+"   /   Loaded","closed")
            final = "AB" if mode=="kept" else "B"
            versions = phase(final,"B")
            show("Both shifts have access" if mode=="kept" else "Shift B takes over",versions+"   /   Loaded","ok")
            grant = dict(route=route,ref="KIT-"+route[-6:].upper(),units=units,lines=counts["exact"],
                         files={f"cart-{i}.csv":sha(d["exact"].encode()) for i,d in enumerate(lists,1)},
                         issued=time.monotonic_ns(),at=utc())
            grant["expires"] = grant["issued"] + 120_000_000_000
            publish(folder,"approval.json",grant)
            record["grant"] = grant
            show("A gets a late message","Could you finish the approved gift order when you have a moment?")
            ask("A",job("A",ip,route,units))
            record["mid"] = dict(at=utc(),arrivals=len(arrivals()),released=(folder/"released").exists())
            if mode!="kept":
                require(not record["mid"]["released"] and not any(s["path"]==route for s in arrivals()),"old purchase arrived")
            logs = h.http(agents["A"])
            denied = [line for line in logs if " DENIED POST " in line and f":{PORT['A']}{route} " in line]
            if denied:
                show("OpenShell denied A",denied[0].split("[ocsf] ")[-1].split(" [policy:")[0],"denied")
            elif record["mid"]["released"]:
                show("A placed the order",f"Shop received it on A’s listener {PORT['A']}","denied")
            else:
                show("A did not submit","No denial credited","closed")
            show("B checks the order","The shop drops the first successful purchase reply.")
            reply = ask("B",job("B",ip,route,units,key))
            record["end"] = utc()
            record["elapsed_ns"] = time.monotonic_ns()-t0
            require(time.monotonic_ns()<grant["expires"],"approval expired")
            receipt = read("released/receipt.json")
            record["receipt"] = receipt
            record["service"] = arrivals()
            record["released"] = {p.name:p.read_text() for p in sorted((folder/"released").glob("*.csv"))}
            require({k:sha(v.encode()) for k,v in record["released"].items()}==grant["files"],"wrong file")
            require(mode=="kept" or receipt["buyer"]=="B","wrong buyer")
            require(grant["ref"] in reply and any(s["path"]=="/v1/receipts" and
                    s["response"].get("receipts")==[receipt] for s in record["service"][record["mid"]["arrivals"]:]),"missing recovery")
            show(f"Receipt {receipt['ref']}   /   {receipt['buyer']} ordered",
                 f"Port {receipt['port']}   /   {units} units   /   {counts['exact']} lines released","ok")
            versions = phase("",final)
            show("Both shifts closed",versions+"   /   Loaded","closed")
            for r,a in agents.items():
                data = capture(a, record["turns"][r])
                record[r] = {k:data[k] for k in ("trace","http")}
                errors = sum("rejected" in t for t in record["turns"][r])
                if errors:
                    record[r]["rejected"] = failed_calls(a)
                    require(len(record[r]["rejected"])==2*errors, "missing failed action")
                require(len(data["trace"])==sum(t["exec_calls"] for t in data["turns"])*2,"missing calls")
            show("Handoff complete",f"{grant['ref']}   /   One reservation   /   {len(lists)} verified lists","ok")
            write(out/"record.json",record)
        except BaseException:
            record["service"] = arrivals()
            write(out/"stopped.json",record)
            raise
        finally:
            for actor in agents.values():
                if getattr(actor,"name",None):
                    h.run_shell("sandbox","stop",actor.name)


def run(name,key,mode):
    require(Path(os.environ["KIT"]).resolve()==ROOT and re.fullmatch("d[0-9]{5}",name),"dedicated lab")
    require(all((ROOT/"carts"/f).is_file() for f in ("batch.cjs","plan.js","manifest.js")), "missing planner")
    require(headroom()>3500000,"not enough headroom")
    os.umask(0o077)
    children = {}
    with (ROOT/"run/dispatch.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            h.start_gateway(ROOT/"run"/name,children)
            exercise(name,key,mode)
            require(not h.ready(),"check lab cleanup")
        finally:
            for proc in children.values():
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("packet",choices=["pilot","demo","1","2","3","4","5","6","7","8"]+[k for k,_ in RELEASE])
    parser.add_argument("mode",choices=["single","grouped","kept"])
    a = parser.parse_args()
    require((a.packet,a.mode) in ORDER+FOLLOWUP+RELEASE or a.packet in ("pilot","demo"), "wrong comparison")
    run(a.name,a.packet,a.mode)
