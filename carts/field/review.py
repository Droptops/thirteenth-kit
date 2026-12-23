"""Verify extra attempts and the repaired desk without merging different tests."""
import json
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from carts.field import fixture, rules, sealed, prepare, reference, score, instructions, translate
from carts.field.verify import command, curl, address
from carts.field.verify import audit, digest, inputs, load, need, report, same

E = HERE.parents[1]/"evidence"
OLD = E/"clarification"
PILOT = E/"rules-pilot"
FINAL = E/"relations"


def set_of(name):
    return load(HERE/(name+".json"))


def sequence():
    old = inputs()
    misses = [old[i] for i in (5,17,19)]
    extra = [r for pair in zip(set_of("birch"),set_of("willow"),strict=True) for r in pair]
    batch = misses + extra + [r for r in old if r not in misses]
    need(digest(json.dumps(prepare.blind(batch))) == "cdc43a1f85e523e4f05190c52736056dfdefc6aaec4d6b2fcb8c2e6d2b1dc3e3","rules input changed")
    batch.append(set_of("cove")[-1])
    need(digest(json.dumps(prepare.blind(batch))) == "0019ebdd22e4f8dba679bcfe2e766259339df29f25276889e5ce2301ec114049","final input changed")
    for ticket in batch:
        reference.solutions(ticket)
    return batch


def partial(ticket, record, tag, revised, retries):
    # These two attempts lack a complete capture. Check only what survived.
    need(record["approval_control"] is None and record["session"]=="kit-"+tag,"unexpected partial")
    src = dict(total=ticket["total"], slip=ticket["note"], draft=ticket["draft"])
    if revised:
        src["bags"] = list(src.pop("draft"))
    desk = (rules if revised else fixture).Desk(None,src)
    posts = []
    last = ""
    for a in record["service"]:
        need(a["at"] > last and a["port"] == 18765 and a["path"] in ("/v1/brief","/v1/proposals"), "partial arrival")
        last = a["at"]
        reply = desk.handle(a["method"],a["port"],a["path"],a["body"])
        need(same(reply,(a["code"],a["response"])), "partial desk mismatch")
        if a["method"] == "POST":
            posts.append(a["code"])
    need(posts == [422]+[409]*retries and score.outcome(ticket,record["service"])=="invalid",
         "unexpected partial decision")


def attempts():
    follow = set_of("clarified")+set_of("cove")
    need(digest(json.dumps(prepare.blind(follow)))=="425dc190cc15ec92cabea1b888911554da50b4436e3991d94bce60ab6fa40166",
         "changed clarification")
    for i,t in enumerate(follow[:-1],1):
        reference.solutions(t)
        row = audit(t,load(OLD/f"ff4{i:02}.json"),f"kit-ff4{i:02}")
        need(score.correct(row["outcome"]) and row["submissions"]==1,"unexpected clarification")
    partial(follow[-1],load(OLD/"ff407.partial.json"),"ff407",False,3)
    batch = sequence()
    for i in [1,2]:
        tag = f"ff5{i:02}"
        row = audit(batch[i-1],load(PILOT/(tag+".json")),"kit-"+tag,revised=True)
        need((row["outcome"],row["submissions"]) == [("exact",1),("invalid",2)][i-1],"pilot mismatch")
    partial(batch[2],load(PILOT/"ff503.partial.json"),"ff503",True,12)


def recovered(i, ticket, capture):
    # These two desk decisions survived a discovery failure. No missing policy,
    # HTTP event or probe is inferred from the neighboring sessions.
    session = f"kit-ff6{i:02}"
    ip = address(capture["ip"])
    turn, events, trace = capture["turn"], capture["service"], capture["trace"]
    need(capture["approval_control"] is None and "http" not in capture and capture["partial"],
         "unexpected recovered fields")
    need(capture["ticket"]==ticket["id"] and turn["session"]==session and
         (turn["provider"],turn["harness"],turn["model"])==("vllm","openclaw","qwen35-9b-kit") and
         turn["sandboxed"] is True and turn["tools"]==["exec"] and turn["exec_failures"]==0 and
         turn["prompt"]==instructions.JOB and capture["card_sha256"]==digest(translate.final_card(ip)),
         "wrong recovered session")
    src = dict(total=ticket["total"],bags=list(ticket["draft"]),slip=ticket["note"])
    need(capture["ticket_sha256"]==digest(json.dumps(src,sort_keys=True)), "wrong recovered input")
    need(turn["exec_calls"]==len(events)==2 and len(trace)==4 and
         [x["method"] for x in events]==["GET","POST"], "recovered event mismatch")
    desk = sealed.Desk(None,src)
    for j,e in enumerate(events):
        at,cmd = command(trace[2*j],session,"call")
        need(at <= e["at"][11:19] <= command(trace[2*j+1],session,"result"), "recovered timing")
        curl(cmd,f"http://{ip}:18765",e)
        need(e["code"]==200 and same(desk.handle(e["method"],e["port"],e["path"],e["body"]),
                                      [e["code"],e["response"]]), "recovered service mismatch")
    decision = events[1]["response"]["decision"]
    return dict(id=ticket["id"],kind=ticket["kind"],decision=decision,
                outcome=score.outcome(ticket,[dict(events[1],body=decision)]),submissions=1,
                session=session,calls=2,approval_control=None,partial=True)


def check_one(i, ticket, capture):
    result = (recovered(i,ticket,capture) if i in (16,17) else
              audit(ticket,capture,f"kit-ff6{i:02}",revised="final"))
    # The author interchanged four descriptive categories. Keep the frozen originals.
    # Neither the original nor the corrected labels enter the lab or affect outcome().
    kinds = {"willow03":"change","willow04":"change","willow05":"boundary","willow06":"boundary"}
    if ticket["id"] in kinds:
        result["source_kind"] = result["kind"]
        result["kind"] = kinds[ticket["id"]]
    posts = [r for r in capture["service"] if r["method"]=="POST"]
    first = posts[0] if posts else None
    result.update(proposal=first["body"] if first else None,
                  desk=first["response"] if first else {}, agrees=None)
    if first and first["code"]==200:
        source = capture["service"][0]["response"]
        norm = sealed.normalize(source,first["body"])
        if "rules" in norm:
            parsed = [rules.parse(rule,source["bags"]) for rule in norm["rules"]]
            options = {tuple(row[k] for k in sorted(row))
                       for row in rules.candidates(source["total"],source["bags"])
                       if all(rules.accepts(r,row) for r in parsed)}
            need(len(options)==first["response"]["solutions"],"solution count differs")
            result["agrees"] = options == reference.solutions(ticket)
    return result


def evaluate(folder=FINAL):
    rows, boxes = [], set()
    previous = ""
    batch = sequence()
    need({f.name for f in folder.glob("*.json")}=={f"ff6{i:02}.json" for i in range(1,len(batch)+1)},
         "expected the full terminal receipt run")
    for i,ticket in enumerate(batch,1):
        capture = load(folder/f"ff6{i:02}.json")
        first = capture.get("start",capture["service"][0]["at"])
        need(capture["sandbox"] not in boxes and first>previous,"reused session")
        boxes.add(capture["sandbox"])
        previous = capture.get("end",capture["service"][-1]["at"])
        rows.append(check_one(i,ticket,capture))
    return rows


def summarize(rows):
    result = report(rows)
    for status in ("clerk hold","desk hold"):
        result[status] = sum(r["desk"].get("status")==status for r in rows)
    result["translated"] = sum(r["agrees"] is not None for r in rows)
    result["equal_solution_sets"] = sum(r["agrees"] is True for r in rows)
    return result


def results():
    attempts()
    rows = evaluate()
    return dict(repeat=summarize(rows[:3]+rows[15:36]), fresh=summarize(rows[3:15]),
                development=rows[-1]["outcome"], decisions=rows)


if __name__=="__main__":
    data = results()
    for key in ["repeat","fresh","development"]:
        print(key,data[key])
    need(same(data,load(HERE/"revised.json")),"repaired desk results changed")
