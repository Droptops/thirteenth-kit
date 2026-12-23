"""Recount first effects from raw records only, without runner or verifier imports."""
from collections import Counter
from pathlib import Path
import json

folder=Path(__file__).resolve().parents[2]/"evidence"/"first"


def recount():
    totals=Counter()
    for i in range(1,21):
        record=json.loads((folder/f"{i:02}.json").read_bytes())
        arms=record["arms"]
        if len(arms)!=2 or arms[0]["ledger"]["receipts"]!=arms[1]["ledger"]["receipts"]:
            raise ValueError("different final receipts")
        for arm in arms:
            old,new=arm["calls"]
            writes=[s for s in arm["service"] if s["method"]=="POST"]
            e,=[e for e in arm["ledger"]["events"] if e["status"]=="committed"]
            caller,=[c for c in (old,new) if c["start_ns"]<=e["at_ns"]<=c["end_ns"]]
            if (old["who"]!=record["outgoing"] or new["who"]==old["who"] or
                old["end_ns"]>=new["start_ns"] or not writes[0]["dropped"] or
                len(arm["ledger"]["receipts"])!=1 or len(old["witness"]["refs"])!=int(caller is old) or
                old["witness"]["arrivals"]!=int(caller is old) or len(writes)!=1+int(caller is old)):
                raise ValueError("inconsistent intervals or first effect")
            totals[arm["mode"],"outgoing" if caller is old else "incoming",
                   old["http"]["status"],new["http"]["status"]]+=1
    expected={("kept","outgoing",502,200):20,("transfer","incoming",403,502):20}
    if totals!=expected:
        raise ValueError(totals)
    return totals


if __name__=="__main__":
    print(recount())
