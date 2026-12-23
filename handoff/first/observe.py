"""Observe the shop's own records. No policy, role, arm or expected result input."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time


def observe(database):
    path = Path(database).resolve()
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        refs = [list(r) for r in db.execute("SELECT path,ref FROM receipts ORDER BY rowid")]
        events = [json.loads(r[0]) for r in db.execute("SELECT record FROM events ORDER BY id")]
    log=path.with_suffix(".jsonl")
    calls=[json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return dict(at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                ns=time.clock_gettime_ns(time.CLOCK_BOOTTIME), refs=refs,
                commits=[e["status"] for e in events if e["action"]=="commit"],
                arrivals=len(calls), digest=hashlib.sha256(json.dumps(calls,sort_keys=True).encode()).hexdigest())


if __name__=="__main__":
    print(json.dumps(observe(sys.argv[1])))
