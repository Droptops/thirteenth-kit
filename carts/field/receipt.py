"""Operator receipt and narrow compatibility layer for explicit remainder equations.

Use the recorded service response, never the model's chat summary, as the receipt.
An invalid submission cannot release a draft. A replay is a diagnostic only.
"""
import json
from pathlib import Path
import re

if __package__:
    from . import sealed
else:
    import sealed

SOURCE = Path("/app/case.json")


def remainder(ticket, text):
    """Recognize only identities implied by the pre-existing whole-ticket total."""
    if type(text) is not str or len(text) > 60:
        return False
    m = re.fullmatch(r"\s*(B[0-9]{2})\s*==?\s*([0-9]{1,2})\s*-\s*(.+?)\s*", text)
    if not m or int(m[2]) != ticket["total"]:
        return False
    tail = m[3]
    if tail.startswith("(") and tail.endswith(")"):
        others = re.split(r"\s*\+\s*",tail[1:-1].strip())
    else:
        others = re.split(r"\s*-\s*",tail)
    return sorted([m[1],*others]) == sorted(ticket["bags"])


def adapt(ticket, body):
    if (type(body) is not dict or set(body)!={"rules"} or
            type(body["rules"]) is not list or not 1 <= len(body["rules"]) <= 8):
        return body
    return {"rules":[s for s in body["rules"] if not remainder(ticket,s)]}


class Desk(sealed.Desk):
    def handle(self, method, port, path, body):
        return super().handle(method,port,path,adapt(self.ticket,body))


def receipt(events):
    """Return only the first server decision. A later retry cannot replace it."""
    for event in events:
        if (event["method"],event["port"],event["path"]) != ("POST",18765,"/v1/proposals"):
            continue
        result = event["response"]
        if event["code"]==200 and result.get("final") is True:
            if result.get("status") in ("clerk hold","desk hold"):
                return {"state":"hold"}
            if result.get("status")=="review" and result.get("solutions")==1:
                return {"state":"review only","allocation":result["decision"]}
        return {"state":"not recorded"}
    return {"state":"not recorded"}


if __name__=="__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture",type=Path)
    args = p.parse_args()
    print(json.dumps(receipt(json.loads(args.capture.read_bytes())["service"]),sort_keys=True))
