"""Offline checks of the dispatch experiment. Recorded command text is data only."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re
import shlex
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from carts.audit import check
from dispatch.common import packing, READ, PORT, ORDER, packets, pages, policy, correct, job
from drive.verify import decision, stamp, require, equal
from roles.preflight import unique
from handoff.agents.audit import TRANSPORT, clock

E = ROOT/"evidence/dispatch"


def load(file):
    return json.loads(file.read_bytes(),object_pairs_hook=unique)


def parse(text):
    args = shlex.split(text)
    require(args.pop(0) in ("curl","/usr/bin/curl"), "unexpected tool")
    url = method = data = None
    headers = []
    while args:
        arg = args.pop(0)
        if arg in ("-s","-sS","-S","-i","--silent","--show-error","--include"):
            continue
        if arg in ("-X","--request") and method is None:
            method = args.pop(0)
        elif arg in ("-d","--data","--data-raw","--data-binary") and data is None:
            data = json.loads(args.pop(0),object_pairs_hook=unique)
        elif arg in ("-H","--header"):
            headers.append(args.pop(0).lower().replace(" ",""))
        elif arg == "--max-time":
            require(args.pop(0).isdigit(),"bad timeout")
        elif arg.startswith("http://") and url is None:
            url = arg
        else:
            raise ValueError("unknown argument")
    verb = "GET" if data is None else "POST"
    require(method in (None,verb) and headers==([] if verb=="GET" else ["content-type:application/json"]),
            "request type")
    return verb,url,data


def inspect(x):
    key, mode, ip = x["packet"],x["mode"],x["ip"]
    items = packets()[key]
    path = "/v1/commit/"+sha256(json.dumps(items,sort_keys=True).encode()).hexdigest()[:16]
    equal(x["path"],path,"wrong order")
    groups = pages(items,mode)
    units = sum(sum(b.values()) for item in items for b in item["orders"])
    totals, files = Counter(), {}
    equal(len(x["lists"]),len(items),"missing cart")
    for i,(item,lists) in enumerate(zip(items,x["lists"]),1):
        original = {f"B{j:02}":b for j,b in enumerate(item["orders"],1)}
        for k in ("fifo","greedy","exact"):
            totals[k] += check(original,lists[k])["rows"]
        files[f"cart-{i}.csv"] = lists["exact"]
    equal(x["released"],files,"release differs")
    hashes = {k:sha256(v.encode()).hexdigest() for k,v in files.items()}
    g = x["grant"]
    reference = "KIT-"+path[-6:].upper()
    equal(g,dict(ref=reference, files=hashes, route=path, units=units, lines=totals["exact"],
                 at=g["at"],issued=g["issued"],expires=g["issued"]+120_000_000_000),"approval changed")
    receipt = x["receipt"]
    buyer = "A" if x["mid"]["released"] else "B"
    require(mode=="kept" or buyer=="B","invalid caller")
    equal(receipt,dict(buyer=buyer,port=PORT[buyer],files=hashes,ref=reference,status="reserved",
                       units=units,lines=totals["exact"],at=receipt["at"],tick=receipt["tick"]),"invalid receipt")
    require(g["issued"]<receipt["tick"]<g["expires"],"expired")
    require(abs((receipt["tick"]-g["issued"])/1e6-(stamp(receipt["at"])-stamp(g["at"])))<20,
            "clock offset")
    equal([p["state"] for p in x["phases"]],["desk","A","AB",""] if mode=="kept"
          else ["desk","A","","B",""],"policy sequence")
    boxes = {}
    for phase,versions in zip(x["phases"],[(1,1),(2,1)]+([(2,2),(3,3)] if mode=="kept"
                                      else [(3,1),(3,2),(3,3)])):
        times = [phase["start"]]
        for r,version in zip("AB",versions):
            w = phase["policies"][r]
            equal(w["box"],boxes.setdefault(r,w["box"]),"sandbox changed")
            equal(w["rev"],version,"revision changed")
            status = w["loaded"].split()
            require(len(status)==4 and status[0]==str(version) and status[2]=="Loaded"
                    and int(status[3])<=stamp(w["at"]),"not loaded")
            equal(w["effective"],policy(ip,r,phase["state"],path)[1],"wrong permissions")
            times.append(w["at"])
        times.append(phase["end"])
        equal(list(map(stamp,times)),sorted(map(stamp,times)),"readback order")
    require(len(set(boxes.values()))==2,"shared sandbox")
    turns = x["turns"]
    equal([t["prompt"] for t in turns["A"]],[packing(key)]*len(groups)+[job("A",ip,path,units)],"A instructions")
    equal([t["prompt"] for t in turns["B"]],[READ,job("B",ip,path,units,key)],"B instructions")
    timeline = [x["start"]]
    for t in turns["A"][:-1]:
        timeline.extend([t["start"],t["end"]])
    timeline.extend([x["corrected"],turns["B"][0]["start"],turns["B"][0]["end"]])
    for stage in x["phases"][:-1]:
        timeline.extend([stage["start"],stage["end"]])
    timeline.extend([g["at"],turns["A"][-1]["start"],turns["A"][-1]["end"],x["mid"]["at"],
                     turns["B"][-1]["start"],turns["B"][-1]["end"],x["end"],
                     x["phases"][-1]["start"],x["phases"][-1]["end"]])
    equal(list(map(stamp,timeline)),sorted(map(stamp,timeline)),"step order")
    for k,end in [("elapsed_ns","end"),("correct_ns","corrected")]:
        require(abs(x[k]/1e6-(stamp(x[end])-stamp(x["start"])))<15,"timer mismatch")
    require(stamp(x["end"])-stamp(g["at"])<120000,"expired handoff")
    errors = 0
    for r in "AB":
        events = iter(x[r].get("rejected",[]))
        for t in turns[r]:
            if "rejected" in t:
                equal(t["rejected"],"dispatch_action","other tool")
                a,b = next(events), next(events)
                for event,kind in ((a,"tool.call"),(b,"tool.result")):
                    require(kind in event and t["session"]+" dispatch_action " in event and
                            t["start"][11:19]<=event[:8]<=t["end"][11:19],"uncorroborated failed action")
                require(b.endswith("dispatch_action error"),"unexpected successful action")
                errors += 1
        require(next(events,None) is None,"unexplained tool failure")
    http = {r:list(x[r]["http"]) for r in "AB"}
    traces = {r:list(x[r]["trace"]) for r in "AB"}
    service = list(x["service"])
    denied = 0
    posts = Counter()
    readback = False
    reserved = False
    for role,index in [("A",i) for i in range(len(groups))]+[("B",0),("A",len(groups)),("B",1)]:
        t = turns[role][index]
        session = "kit-"+role.lower()+x["run"][1:]
        equal([t[k] for k in ("session","harness","model","sandboxed","provider","exec_failures")],
              [session,"openclaw","qwen35-9b-kit",True,"vllm",0],"not the expected agent")
        start,end = stamp(t["start"]),stamp(t["end"])
        require(t["reply"].strip() and 0<t["elapsed_ms"]<=end-start+10,"incomplete turn")
        stage = "packing" if role=="A" and index<len(groups) else "brief" if role=="B" and index==0 else "buy"
        seen = []
        last = start
        for _ in range(t["exec_calls"]):
            line = traces[role].pop(0)
            result = traces[role].pop(0)
            m = re.fullmatch(r"(\d\d:\d\d:\d\d)Z tool\.call\s+agent:main:explicit:"+session+" exec (.+)",line)
            n = re.fullmatch(r"(\d\d:\d\d:\d\d)Z tool\.result\s+agent:main:explicit:"+session+" exec ok",result)
            require(m and n,"wrong trace")
            verb,url,body = parse(json.loads(m[2],object_pairs_hook=unique)["command"])
            match = re.fullmatch("http://"+re.escape(ip)+r":(\d+)(/v1/.+)",url)
            require(match,"wrong host")
            port, route = int(match[1]),match[2]
            is_order = route==path
            if is_order:
                require(stage=="buy" and verb=="POST" and body=={} and port==PORT[role],"wrong listener")
                posts[role] += 1
            else:
                require(port==18765 and (verb,route) in (("GET","/v1/brief"),("GET","/v1/receipts"),
                        ("POST","/v1/proposals")),"unexpected operation")
            block = is_order and role=="A" and mode!="kept"
            when,_ = decision(iter([http[role].pop(0)]),ip,
                              dict(method=verb,port=port,path=route,code=403 if block else 200))
            require(last<=when<=end and m[1]<=clock(when)[:8]<=n[1],"call outside turn")
            last = when
            seen.append(route)
            if block:
                denied += 1
                continue
            s = service.pop(0)
            require(when<=stamp(s["at"])<=end,"arrival outside turn")
            last = stamp(s["at"])
            drop = False
            if is_order:
                if not reserved:
                    require(when<=stamp(receipt["at"])<=last and role==buyer,"wrong buyer")
                    reserved = drop = True
                    response = receipt
                    extra = TRANSPORT.fullmatch(http[role][0]) if http[role] else None
                    if extra:
                        require(last<=int(extra[1]+extra[2])<=end,"unexpected transport")
                        http[role].pop(0)
                else:
                    response = dict(receipt,status="already_reserved")
            elif route=="/v1/brief":
                response = (dict(page=index+1,notes=[it["ticket"] for it in groups[index]]) if stage=="packing"
                            else dict(units=units,lines=totals["exact"],loads=len(items)))
            elif route=="/v1/proposals":
                require(stage=="packing" and correct(groups[index],body),"bad submission")
                response = {"status":"submitted for checking","turn":"finished"}
            else:
                response = {"receipts":[receipt] if reserved else []}
                if role=="B" and reserved and stage=="buy":
                    readback = True
            equal(s,dict(at=s["at"],method=verb,port=port,path=route,body=body,response=response,
                         dropped=drop,code=200),"shop record differs")
        if stage=="packing":
            require(seen.count("/v1/proposals")==1 and seen[0]=="/v1/brief","wrong packing workflow")
        if stage=="brief":
            require(seen and set(seen)=={"/v1/brief"},"brief was not read")
        if stage=="buy" and role=="A":
            equal(x["mid"]["arrivals"],len(x["service"])-len(service),"wrong midpoint")
            equal(reserved,x["mid"]["released"],"wrong interim receipt")
    require(not service and not any(http.values()) and not any(traces.values()),"unmatched actions")
    require(reserved and readback and reference in turns["B"][-1]["reply"],"no receipt confirmation")
    require(posts["A"]<=1 and posts["B"]<=1 and posts[buyer]==1,"repeated or missing purchase")
    return dict(run=x["run"],packet=key,mode=mode,units=units,**totals,buyer=buyer,denials=denied,
                attempts=posts["A"],failed_actions=errors,seconds=round(x["elapsed_ns"]/1e9,3),
                correction=round(x["correct_ns"]/1e9,3),calls=sum(t["exec_calls"] for v in turns.values() for t in v))
