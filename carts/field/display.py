"""Build the read-only slip viewer from audited decisions. Never accepts live orders."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from carts.field import review
from carts.field.verify import EVIDENCE, inputs, load, need, report, score, verify


def render(rows, folder=EVIDENCE):
    records = []
    for case, result in zip(inputs(), rows, strict=True):
        capture = load(folder/(result["session"][4:]+".json"))
        requests = [f"{s['code']} · {s['method']} {s['path']}" for s in capture["service"]]
        tag = case["id"]
        records.append(dict(**case, label=tag[:-2].title()+" "+tag[-2:], right=score.correct(result["outcome"]),
                            decision=result["decision"], session=result["session"],
                            reply=capture["turn"]["reply"], requests=requests))
    revised = review.results()
    for ticket, row in zip(review.sequence(),revised["decisions"],strict=True):
        tag = ticket["id"]
        row.update(label=tag[:-2].title()+" "+tag[-2:], right=score.correct(row["outcome"]),
                   expected=ticket["expected"],total=ticket["total"],note=ticket["note"])
    data = dict(summary=report(rows), rows=records, revised=revised)
    return "window.packingTrial = " + json.dumps(data, ensure_ascii=False, indent=2) + ";\n"


def check(build=False):
    _, rows = verify()
    outputs = {"results.json": json.dumps(dict(summary=report(rows), decisions=rows),indent=2)+"\n",
               "revised.json": json.dumps(review.results(),indent=2)+"\n",
               "cases.js": render(rows)}
    for name, content in outputs.items():
        path = HERE/name
        if build:
            path.write_text(content,encoding="utf-8",newline="\n")
        need(path.read_text(encoding="utf-8")==content, f"Display differs from evidence in {name}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--build",action="store_true")
    check(p.parse_args().build)
