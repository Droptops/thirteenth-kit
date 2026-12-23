"""Make the public table directly from checked records."""
from datetime import datetime, timezone
import csv
import io
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from handoff.first.verify import E, HERE, load, verify, inspect_pair, require


def artifacts():
    out=io.StringIO()
    w=csv.writer(out,lineterminator="\n")
    w.writerow(["pair","arm","off_shift","on_shift","kits","USD","off_revision","off_http",
                "arrivals_before_incoming","receipts_before_incoming","incoming_http",
                "first_commit_by","final_receipts","record"])
    cases=[]
    for i in range(1,verify()+1):
        name=f"{i:02}.json"
        x=load(E/name)
        first=inspect_pair(x,i)
        case=dict(number=f"{i:02}",kits=x["order"]["qty"],total=x["order"]["total"])
        for arm_index,a in enumerate(x["arms"]):
            c,d=a["calls"]
            mode=a["mode"]
            w.writerow([i,mode,c["who"],d["who"],case["kits"],case["total"],c["revision"],
                        c["http"]["status"],c["witness"]["arrivals"],len(c["witness"]["refs"]),
                        d["http"]["status"],first[mode],len(a["ledger"]["receipts"]),
                        "https://droptops.github.io/thirteenth-kit/evidence/first/"+name])
            posts=[line for line in x["events"][c["who"]] if "HTTP:POST" in line]
            seconds,ms=posts[arm_index][1:].split("]")[0].split(".")
            decision_time=datetime.fromtimestamp(int(seconds),timezone.utc).strftime("%H:%M:%S")+"."+ms
            case[mode]=dict(first=first[mode],off=c["who"],on=d["who"],rev=c["revision"],
                     status=c["http"]["status"],arrivals=c["witness"]["arrivals"],
                     receipts=len(c["witness"]["refs"]),ref=a["ledger"]["receipts"][0]["ref"],
                     time=decision_time)
        cases.append(case)
    return {"results.csv":out.getvalue(),"data.js":"window.shiftCases = "+json.dumps(cases,indent=2)+";\n"}


if __name__=="__main__":
    for name,text in artifacts().items():
        if sys.argv[1:]==["--build"]:
            (HERE/name).write_text(text,encoding="utf-8",newline="\n")
        require((HERE/name).read_text(encoding="utf-8")==text,f"page differs from verified records: {name}")
