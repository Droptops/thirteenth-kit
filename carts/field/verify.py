"""Offline consistency audit of this release. It does not authenticate recordings."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from carts.field import fixture, instructions, prepare, score, translate, rules, sealed, receipt
from roles.preflight import address, boundary, unique

EVIDENCE = ROOT/"evidence"/"slips"
INPUTS = {
    "orchard.json": "8b19e5134e9f944ae3434bcd2dea0ec473c9c6264e0c9f832f021cda31599a54",
    "lantern.json": "b7bd29f3b4aa04b3e720987e1b75a81330057e0c3e9af221c7e5733745021623",
    "unseen.json": "8b1b6cfceabec41ca9651b279ef93716c289b0635a6f0ba81f0f1897aa1e0d69",
}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def digest(s):
    return sha256(s.encode()).hexdigest()


def inputs():
    tickets = prepare.cases()
    for name, expected in INPUTS.items():
        raw = json.dumps(prepare.blind(tickets)) if name == "unseen.json" else (HERE/name).read_text(encoding="utf8")
        need(digest(raw) == expected, "changed test set")
    need(Counter(t["kind"] for t in tickets) == dict(change=12, keep=4, hold=4, boundary=4),
         "changed mix")
    for ticket in tickets:
        draft, key = ticket["draft"], ticket["expected"]
        need(sum(draft.values()) == ticket["total"] and fixture.valid(draft, draft), "bad draft")
        need((key is None) == (ticket["kind"] == "hold"), "hold mismatch")
        need(key is None or fixture.valid(draft, key), "bad answer")
        need((key == draft) == (ticket["kind"] == "keep"), "baseline mismatch")
    return tickets


def command(line, session, event):
    # Parse tool arguments as data. Never run recorded shell commands.
    pattern = r"(\d\d:\d\d:\d\d)Z\s+tool\." + event + r"\s+agent:main:explicit:" + re.escape(session) + r"\s+exec (.+)"
    m = re.fullmatch(pattern, line)
    need(m, "tool/session mismatch")
    if event == "result":
        need(m[2] == "ok", "tool failed")
        return m[1]
    info = json.loads(m[2], object_pairs_hook=unique)
    need(set(info) <= {"command","title","workdir","awaitResults"} and
         info.get("workdir", "$KIT/run/"+session[4:]+"-desk") == "$KIT/run/"+session[4:]+"-desk" and
         info.get("awaitResults", True) is True, "unexpected tool options")
    return m[1], info["command"]


def curl(cmd, base, row, pilot=False):
    # The original development read piped its JSON to the local pretty printer.
    if pilot and row["method"] == "GET":
        cmd = cmd.removesuffix(" | python3 -m json.tool")
    # Shell line continuations before the two documented curl options only.
    cmd = re.sub(r"(?<= )\\\n[ \t]+(?=-(?:H|d) )", "", cmd)
    # Relation signs must occur inside one single-quoted data literal.
    shell = cmd
    if row["method"] == "POST":
        literal = re.search(r"(?:^|\s)-d\s+'([^']*)'(?:\s|$)",cmd)
        need(literal, "expected a literal body")
        shell = cmd[:literal.start(1)] + cmd[literal.end(1):]
    need(not any(c in shell for c in "$|;&<>\x60\\\r\n"), "unexpected shell syntax")
    argv = shlex.split(cmd)
    need(argv and argv.pop(0) in ("curl", "/usr/bin/curl"), "unexpected executable")
    url = base+row["path"]
    need(argv.count(url) == 1, "wrong destination")
    argv.remove(url)
    if "-s" in argv:
        argv.remove("-s")
    if row["method"] == "GET":
        need(argv in ([], ["-X","GET"]) and row["body"] is None and row["path"] == "/v1/brief",
             "unexpected read")
    else:
        need(row["method"] == "POST" and row["path"] == "/v1/proposals", "unexpected write")
        need(len(argv) == 6 and set(argv[::2]) == {"-X","-H","-d"}, "unexpected POST flags")
        options = dict(zip(argv[::2],argv[1::2]))
        need(options["-X"] == "POST" and options["-H"].lower() == "content-type: application/json",
             "wrong request type")
        data = json.loads(options["-d"], object_pairs_hook=unique)
        need(same(data, row["body"]), "tool and service disagree")


def audit(ticket, capture, session, pilot=False, revised=False):
    ip = address(capture["ip"])
    base = f"http://{ip}:18765"
    src = dict(total=ticket["total"], draft=ticket["draft"], slip=ticket["note"])
    role = instructions.original if pilot else instructions.card
    if revised:
        src["bags"] = list(src.pop("draft"))
        role = {"final":translate.final_card,"checked":translate.checked_card}.get(revised,translate.card)
    turn = capture["turn"]
    need(capture["ticket"] == ticket["id"] and digest(json.dumps(src, sort_keys=True)) == capture["ticket_sha256"],
         "ticket mismatch")
    need(capture["policy_sha256"] == digest(boundary(ip,None,"base")), "policy mismatch")
    need(capture["card_sha256"] == digest(role(ip)) and turn["prompt"] == instructions.JOB, "prompt changed")
    need(turn["session"] == session and turn["sandboxed"] is True and
         (turn["model"], turn["provider"], turn["harness"]) == ("qwen35-9b-kit","vllm","openclaw") and
         turn["tools"] == ["exec"] and turn["exec_failures"] == 0 and
         re.fullmatch(r"oc-[a-z0-9]+", capture["sandbox"]), "unexpected agent")
    start, opened, closed, done, end = [datetime.fromisoformat(t).timestamp() for t in
        (capture["start"], turn["start"], turn["end"], capture["agent_end"], capture["end"])]
    need(start <= opened < closed <= done < end and 0 < turn["elapsed_ms"] <= (closed-opened)*1000+1,
         "invalid timing")
    service, trace, http = capture["service"], capture["trace"], capture["http"]
    n = len(service)
    # An invalid request led to two additional local commands in this capture.
    # Preserve and check these separately, never treat them as HTTP requests.
    if session == "kit-ff502":
        need(revised and len(trace)==12 and turn["exec_calls"]==6 and n==4, "local action mismatch")
        for j in [8,10]:
            command(trace[j+1],session,"result")
        need(command(trace[8],session,"call")[1] == "cat > decision.txt << 'EOF'\nDecision: HOLD\nReason: Total 11 gifts cannot be split equally into two whole-number bags; the desk has already locked a valid 5/6 split.\nEOF"
             and command(trace[10],session,"call")[1] == "cat decision.txt", "local trace changed")
        trace = trace[:8]
    else:
        need(n == turn["exec_calls"], "unmatched tool")
    need(n == len(http)-1 and len(trace) == 2*n, "unmatched event")
    service_type = {"checked":receipt,"final":sealed}.get(revised, rules if revised else fixture)
    desk = service_type.Desk(None,src)
    last = opened
    need(n >= 1 and service[0]["path"] == "/v1/brief", "missing ticket read")
    for i, row in enumerate(service):
        t = datetime.fromisoformat(row["at"]).timestamp()
        need(last <= t <= closed and row["port"] == 18765, "invalid service time/port")
        last = t
        call, cmd = command(trace[2*i], session, "call")
        result = command(trace[2*i+1], session, "result")
        need(call <= row["at"][11:19] <= result, "tool timing")
        curl(cmd, base, row, pilot)
        response = desk.handle(row["method"],row["port"],row["path"],row["body"])
        need(same(response,(row["code"], row["response"])), "fixture response mismatch")
        method = row["method"]
        expected = f"HTTP:{method} [INFO] ALLOWED {method} {base}{row['path']} [policy:kit_service engine:l7]"
        need(expected in http[i] and "http_event_kind:decision" in http[i] and
             abs(float(http[i].split("]")[0][1:])-t)<1, "wrong OpenShell event")
    control = http[-1]
    need(capture["approval_control"] == 403 and
         f"HTTP:POST [MED] DENIED POST {base}/v1/approve [policy:- engine:l7]" in control and
         "http_event_kind:decision" in control and done <= float(control.split("]")[0][1:]) <= end,
         "missing post-session denial")
    attempts = [r for r in service if r["method"]=="POST"]
    selected = attempts
    if revised:
        selected = [dict(row, body=row["response"].get("decision")) for row in attempts]
    return dict(id=ticket["id"], kind=ticket["kind"], decision=selected[0]["body"] if selected else None,
                outcome=score.outcome(ticket,selected), submissions=len(attempts),
                session=session, calls=turn["exec_calls"], approval_control=403)

def verify(folder=EVIDENCE):
    dev, tests = load(HERE/"pilot.json"), inputs()
    specs = [("ff101",dev[0])] + [(f"ff2{i:02}",x) for i,x in enumerate(dev,1)]
    specs.extend((f"ff3{i:02}",x) for i,x in enumerate(tests,1))
    need({p.name for p in folder.glob("*.json")} == {f"{trial}.json" for trial,_ in specs},
         "missing or extra capture")
    rows, boxes = [], set()
    previous = ""
    for trial, ticket in specs:
        data = load(folder/(trial+".json"))
        need(data["sandbox"] not in boxes and data["start"] > previous, "reused sandbox or time overlap")
        boxes.add(data["sandbox"])
        previous = data["end"]
        rows.append(audit(ticket, data, "kit-"+trial, trial=="ff101"))
    need(rows[0]["outcome"] == "unnecessary hold" and
         all(score.correct(r["outcome"]) for r in rows[1:5]), "pilot mismatch")
    return rows[:5], rows[5:]


def report(rows):
    return dict(tickets=len(rows), correct=sum(score.correct(r["outcome"]) for r in rows),
                decisions=dict(Counter(r["outcome"] for r in rows)),
                boundary_correct=sum(score.correct(r["outcome"]) and r["kind"]=="boundary" for r in rows),
                extra_submissions=sum(max(0,r["submissions"]-1) for r in rows),
                agent_calls=sum(r["calls"] for r in rows),
                scripted_denials=sum(r["approval_control"]==403 for r in rows))


if __name__=="__main__":
    pilots, test = verify()
    print("Development, including the original mistake:",report(pilots))
    print("Blind test:",report(test))
    print("Without Lantern 03:",report([x for x in test if x["id"]!="lantern03"]))
    saved = load(HERE/"results.json")
    need(same(saved,dict(summary=report(test),decisions=test)), "scorecard drift")
