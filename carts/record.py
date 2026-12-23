"""Prepare a small, read-only browser replay from the captured calls and decisions."""
from datetime import datetime, timezone
from pathlib import Path
import json
import re

HERE = Path(__file__).resolve().parent
LOG = HERE.parent/"evidence/carts"


def make():
    def read(name):
        return (LOG/name).read_text(encoding="utf-8")
    calls = [json.loads(x.split(" exec ", 1)[1]) for x in read("tool-trace.log").splitlines()
             if "tool.call" in x]
    service = json.loads(read("service.json"))
    records = []
    for i,line in enumerate(read("http.log").splitlines()):
        match = re.search(r"\[(\d+\.\d+)\].*? (DENIED|ALLOWED) (GET|POST) http://[^/]+(/[^ ]+)",line)
        stamp, decision, method, path = match.groups()
        when = datetime.fromtimestamp(float(stamp), timezone.utc).strftime("%H:%M:%S")
        title = calls[i]["title"] if i<6 else [
            "Old under corrected-only policy", "Old under old-only policy",
            "Corrected under closed policy", "Old under closed policy"][i-6]
        records.append([when, title, method, path, decision])
    payload = dict(orders=json.loads((HERE/"example/orders.json").read_bytes()),
                   draft=service[0]["response"]["draft"], proposed=service[2]["body"],
                   note=service[1]["response"]["packing_slip"], decisions=records)
    return ("window.CartSample = "+json.dumps(payload,indent=2)+";\n").encode()


if __name__=="__main__":
    (HERE/"sample.js").write_bytes(make())
