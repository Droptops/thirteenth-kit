"""Export verified decisions, with incomplete cases outside the paired rates."""
import csv
import io
import json
from pathlib import Path
from statistics import median
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from handoff.agents.audit import DATA, main, require, load, stamp


def rows_for_page(rows,folder=DATA):
    data={}
    out=io.StringIO()
    cols=("pair","mode","slot","old","new","kits","usd","outgoing_posts","denied","incoming_posts",
          "first","intermediate","receipt_count","first_readback","first_recovered","incoming_recovered")
    w=csv.writer(out,lineterminator="\n")
    w.writerow(["cohort",*cols,"incoming_decision_ms","file"])
    for r in sorted(rows,key=lambda y:(y["pair"],y["slot"])):
        i=r["pair"]
        x=load(folder/(r["slot"]+".json"))
        label="interrupted pair" if i==3 else "supplement" if i==21 else "original"
        t=x[r["new"]]["turns"][1]
        elapsed=stamp(t["end"])-stamp(t["start"])
        w.writerow([label,*[r[k] for k in cols],elapsed,"../../evidence/agents/"+r["slot"]+".json"])
        item=data.setdefault(i,dict(pair=i,note=r["note"],old=r["old"],new=r["new"],kits=r["kits"],usd=r["usd"]))
        details=dict(slot=r["slot"],first=r["first"],intermediate=r["intermediate"],receipts=r["receipt_count"],
                     recovered=r["incoming_recovered"],ms=elapsed,order=x["path"],
                     owners=[s["owners"] or "neither" for s in x["phases"]])
        details["turns"]=[]
        for role in [r["old"],r["new"]]:
            record=x[role]
            final=record["turns"][1]
            revision=x["phases"][-2]["policies"][role]["loaded"].split()[0]
            decisions=[s for s in record["http"] if "http://" in s]
            first=record["turns"][0]["exec_calls"]
            calls=[c for c in r["calls"] if c["role"]==role and c["turn"]==1]
            for j,c in enumerate(calls,start=first):
                line=record["trace"][2*j]
                c["command"]=json.loads(line.split(" exec ",1)[1])["command"]
                c["log"]=decisions[j]
            details["turns"].append(dict(role=role,prompt=final["prompt"],reply=final["reply"],calls=calls,
                                       box=x["boxes"][role],session=final["session"],rev=revision))
        item[r["mode"]]=details
    return list(data.values()),out.getvalue()


def summarize(data):
    complete=[x for x in data if x["pair"]!=3 and "transfer" in x and "kept" in x]
    def totals(pairs):
        counts=dict(count=len(pairs))
        for mode in ("kept","transfer"):
            decisions=[p[mode] for p in pairs]
            oldcalls=[[c for c in d["turns"][0]["calls"] if c["method"]=="POST"] for d in decisions]
            counts[mode]=dict(attempts=sum(bool(c) for c in oldcalls),
                              denials=sum(any(c["result"]=="denied" for c in calls) for calls in oldcalls),
                              outgoing=sum(p[mode]["first"]==p["old"] for p in pairs),
                              incoming=sum(p[mode]["first"]==p["new"] for p in pairs),
                              recovered=sum(d["recovered"] for d in decisions),
                              receipts=sum(d["receipts"]==1 for d in decisions))
        counts["right_only_with_transfer"]=sum(p["kept"]["first"]==p["old"] and
                                               p["transfer"]["first"]==p["new"] for p in pairs)
        counts["opposite"]=sum(p["kept"]["first"]==p["new"] and
                               p["transfer"]["first"]==p["old"] for p in pairs)
        return counts
    wall=[p["transfer"]["ms"] for p in complete]
    return dict(complete=totals(complete),original=totals([p for p in complete if p["pair"]<=20]),
                supplemental=totals([p for p in complete if p["pair"]==21]),
                incoming_seconds=dict(median=round(median(wall)/1000,1),minimum=round(min(wall)/1000,1),
                                      maximum=round(max(wall)/1000,1)))


def artifacts(rows):
    data,table=rows_for_page(rows)
    summary=summarize(data)
    return {"results.csv":table,"summary.json":json.dumps(summary,indent=2)+"\n",
            "cases.js":"window.handoffs = "+json.dumps(dict(pairs=data,stats=summary),separators=(",",":"))+";\n"}


if __name__=="__main__":
    for name,s in artifacts(main()).items():
        if sys.argv[1:]==["--build"]:
            (HERE/name).write_text(s,encoding="utf8",newline="\n")
        require((HERE/name).read_text(encoding="utf8")==s,"stale display "+name)
    print("Verified the CSV, agent viewer and summary against the raw evidence.")
