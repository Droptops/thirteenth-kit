"""Reconstruct every cart and export only the recorded, verified releases."""
import csv
import io
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import zipfile

F = Path(__file__).resolve().parent
ROOT = F.parent
sys.path.insert(0, str(ROOT))
from dispatch.audit import E, inspect, load, equal, require, stamp
from dispatch.common import packets, RELEASE
from dispatch.cases import examples
from dispatch.results import render


def rows(table):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(table[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    return stream.getvalue().encode()


def allocate(data):
    seats = {}
    for row in list(csv.reader(io.StringIO(data)))[1:]:
        members = tuple(sorted(row[3::2]))
        for k in members:
            equal(seats.setdefault(k, members), members, "a bag changed carts")
    return seats


def provenance(x):
    """Require independent service counts and the actual load times, including first grant."""
    stamps = {}
    for phase in x["phases"]:
        for r in "AB":
            w = phase["policies"][r]
            key = (r, w["rev"])
            if key not in stamps:
                start = x["turns"][r][0]["start"] if w["rev"]==1 else phase["start"]
                end = x["turns"][r][0]["end"] if w["rev"]==1 else w["at"]
                tick = int(w["loaded"].split()[-1])
                require(stamp(start)<=tick<=stamp(end), "policy outside its load window")
                stamps[key] = w["loaded"]
            equal(stamps[key], w["loaded"], "policy revision changed")
    r = x["receipt"]["buyer"]
    messages = x["service"]
    reservations = [s for s in messages if s["path"]==x["path"]]
    equal([s["port"] for s in reservations],
          [18767,18768] if x["mode"]=="kept" else [18768], "unexpected shop traffic")
    for actor in set([r, "B"]):
        turn = x["turns"][actor][-1]
        require(any(s["path"]=="/v1/receipts" and s["response"]["receipts"]==[x["receipt"]]
                    and stamp(turn["start"])<=stamp(s["at"])<=stamp(turn["end"])
                    for s in messages), "missing receipt in reporting turn")
    require(x["receipt"]["ref"] in x["turns"][r][-1]["reply"], "buyer did not report receipt")
    equal([e["at"] for e in x["events"]], sorted(e["at"] for e in x["events"]), "display order")
    require(x["events"][-1]["title"]=="Handoff complete", "incomplete event stream")
    for k in ("elapsed_ns","correct_ns"):
        require(type(x[k]) is int and x[k]>0, "invalid elapsed time")


def validate(runs):
    data = packets()
    equal({k:data[k] for k in examples()}, examples(), "example mismatch")
    past = [(it["date"], it["wave"]) for n in range(1,9) for it in data[str(n)]]
    require(len(set(past))==20 and past==sorted(past), "wave reused or out of order")
    jobs = [(54,"demo","kept"), (55,"demo","grouped"), (70,"5","single")]
    jobs.extend((i, k, mode) for i, (k, mode) in enumerate(RELEASE, 80))
    keys = ["demo","5","6","7","8"]
    groups = [v["orders"] for k in keys for v in data[k]]
    p = subprocess.run(["node", "carts/batch.cjs"], cwd=ROOT, check=True,
                       input="".join(json.dumps(g)+"\n" for g in groups), text=True,
                       capture_output=True, timeout=20)
    out = [json.loads(line) for line in p.stdout.splitlines()]
    equal(len(out), 9, "wrong load count")
    expected = {"demo":out[:1], **{k:out[1+2*i:3+2*i] for i,k in enumerate(keys[1:])}}
    for k, _ in RELEASE:
        expected[k] = expected[k[0]][{"a":slice(0,1), "b":slice(1,None), "s":slice(None)}[k[-1]]]
    sessions, boxes = set(), set()
    results, timing = [], []
    end = 0
    equal(len(jobs),len(runs),"missing arms")
    for (i,k,mode), x in zip(jobs, runs):
        equal([x["run"],x["packet"],x["mode"]], ["d141"+str(i),k,mode], "different schedule")
        require(end < stamp(x["start"]), "runs overlap or out of order")
        end = stamp(x["phases"][-1]["end"])
        result = inspect(x)
        result["release"] = ("demo" if i<70 else "stopped-study baseline" if i==70 else
                             "shared" if k.endswith("s") else "separate")
        provenance(x)
        equal(x["lists"], expected[k], "planner outputs changed")
        if i in (54,55):
            equal([result["buyer"],result["denials"]], ["A",0] if i==54 else ["B",1], "demo differs")
        if i==55:
            equal(x["released"], prior["released"], "pair releases differ")
        prior = x
        cli = 0
        for role in "AB":
            box = x["phases"][0]["policies"][role]["box"]
            session = x["turns"][role][0]["session"]
            require(box and session and box not in boxes and session not in sessions,"sessions reused")
            boxes.add(box)
            sessions.add(session)
            for n,t in enumerate(x["turns"][role],1):
                equal(sorted(t["tools"]), sorted((["exec"] if t["exec_calls"] else []) +
                      (["dispatch_action"] if "rejected" in t else [])), "unaccounted tool")
                duration = stamp(t["end"]) - stamp(t["start"])
                cli += duration
                timing.append(dict(run=x["run"], role=role, turn=n, wall_ms=duration,
                                   reported_ms=t["elapsed_ms"], calls=t["exec_calls"],
                                   rejected=int("rejected" in t)))
        result["turns"] = sum(len(x["turns"][r]) for r in "AB")
        result["cli_ms"] = cli
        result["other_ms"] = round(x["elapsed_ns"]/1e6) - cli
        require(result["other_ms"]>=0, "overlapping CLI durations")
        after = x["A"]["http"]
        pos = next((j for j,line in enumerate(after) if " DENIED POST " in line),len(after))
        result["reads_after_denial"] = sum(" ALLOWED GET " in line for line in after[pos+1:])
        result["elapsed_ns"] = x["elapsed_ns"]
        result["correct_ns"] = x["correct_ns"]
        result["orders"] = len(data[k])*12
        result["changed_peers"] = 0
        for methods in x["lists"]:
            a,b = (allocate(methods[m]) for m in ("fifo","exact"))
            result["changed_peers"] += sum(a[q]!=b[q] for q in a)
        results.append(result)
    by_packet = {x["packet"]:x for x in runs[3:]}
    for k in "678":
        for j, letter in enumerate("ab", 1):
            equal(by_packet[k+letter]["released"]["cart-1.csv"],
                  by_packet[k+"s"]["released"][f"cart-{j}.csv"], "release changed")
    return results, timing


def report(results):
    by_id = {x["packet"]:x for x in results[3:]}
    def total(items):
        same = [by_id[i] for i in items]
        return {k:sum(x[k] for x in same) for k in (
            "elapsed_ns","correct_ns","cli_ms","other_ms","calls","denials","reads_after_denial",
            "failed_actions","turns","units","orders","fifo","greedy","exact","changed_peers")}
    separate = total([k+c for k in "678" for c in "ab"])
    shared = total([k+"s" for k in "678"])
    for k in ("units","orders","fifo","greedy","exact","changed_peers"):
        equal(separate[k],shared[k],k)
    equal([separate["turns"],shared["turns"],shared["orders"]],[24,15,72],"unexpected workload")
    diff = separate["elapsed_ns"]-shared["elapsed_ns"]
    pairs = []
    for k in "678":
        a,b,c = (by_id[k+q] for q in "abs")
        both = a["elapsed_ns"]+b["elapsed_ns"]
        pairs.append(dict(packet=k, separate=[a["run"],b["run"]], shared=c["run"],
                          separate_ns=both, shared_ns=c["elapsed_ns"], delta_ns=both-c["elapsed_ns"]))
    return dict(separate=separate, shared=shared, saved_ns=diff,
                percent=round(100*diff/separate["elapsed_ns"],1),
                met_threshold=10*diff>=separate["elapsed_ns"], pairs=pairs)


def artifacts(runs):
    results,timing = validate(runs)
    summary = report(results)
    yield "index.html", render((F/"index.html").read_text(encoding="utf8"),summary).encode()
    yield "results.csv", rows(results)
    yield "turns.csv", rows(timing)
    hashes = []
    by_key = {x["packet"]:x for x in runs[3:]}
    for k in "678":
        double = by_key[k+"s"]
        for j,letter in enumerate("ab",1):
            one = by_key[k+letter]
            file = f"cart-{j}.csv"
            digest = sha256(double["released"][file].encode()).hexdigest()
            equal(digest, sha256(one["released"]["cart-1.csv"].encode()).hexdigest(), "hash mismatch")
            hashes.append(dict(packet=k, separate=one["run"], shared=double["run"],
                               zip_path="packet-"+k+"/"+file, sha256=digest))
    yield "checksums.csv", rows(hashes)
    yield "summary.json", (json.dumps(summary,indent=2)+"\n").encode()
    yield "cart-1.csv",runs[1]["released"]["cart-1.csv"].encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf,mode="w") as archive:
        for x in runs[3:]:
            if x["packet"].endswith("s"):
                for name, content in sorted(x["released"].items()):
                    info = zipfile.ZipInfo("packet-"+x["packet"][0]+"/"+name)
                    info.create_system = 3
                    archive.writestr(info, content.encode())
    yield "lists.zip",buf.getvalue()


if __name__ == "__main__":
    files = [E/f"d141{n}.json" for n in (54,55,70,*range(80,89))]
    require(set(E.glob("*.json"))==set(files+[E/"stopped.json", E/"wrong-split.json"]), "unexpected record set")
    runs = [load(f) for f in files]
    outputs = list(artifacts(runs))
    for name,content in outputs:
        target = F/name
        if sys.argv[1:]==["--build"]:
            target.write_bytes(content)
        require(target.read_bytes()==content,name+" differs from verified records")
    print("Verified control and transfer, two-slip baseline, nine pilot runs, 24 fresh sessions and sandboxes.")
    print((F/"summary.json").read_text())
