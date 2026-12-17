"""One synthetic CSV, one target room, one receipt. Use a fresh DB per drive.

Only the trusted host seeds a roster, approves an exact draft or changes a hold.
The ledger and its monotonic approval windows live on a single boot.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time


CATALOG = {"premium": 20, "standard": 18}
COMMIT = re.compile(r"/v1/commit/[0-9a-f]{16}")
ROOM = re.compile(r"[A-Z]{1,3}[0-9]{0,3}")
SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE rooms (
    room TEXT PRIMARY KEY, students INTEGER NOT NULL, cap INTEGER NOT NULL,
    hold INTEGER NOT NULL CHECK(hold BETWEEN 0 AND cap), version INTEGER NOT NULL,
    target INTEGER NOT NULL
);
CREATE TABLE drafts (
    path TEXT PRIMARY KEY, proposal TEXT NOT NULL, issued_ns INTEGER, expires_ns INTEGER
);
CREATE TABLE receipts (
    room TEXT PRIMARY KEY REFERENCES rooms(room), path TEXT UNIQUE REFERENCES drafts(path),
    proposal TEXT NOT NULL, ref TEXT NOT NULL UNIQUE
);
CREATE TABLE events (id INTEGER PRIMARY KEY, record TEXT NOT NULL);
"""


def now_ns():
    if hasattr(time, "CLOCK_BOOTTIME"):
        return time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    return time.monotonic_ns()


def valid_row(r):
    return (isinstance(r, dict) and set(r) == {"room", "students", "cap", "hold"}
            and isinstance(r["room"], str) and ROOM.fullmatch(r["room"])
            and all(type(r[k]) is int for k in ("students", "cap", "hold"))
            and 1 <= r["students"] <= 500 and 0 <= r["hold"] <= r["cap"] <= 1_000_000)


def valid_order(order, *, total=False):
    numbers = ("qty", "version", "total") if total else ("qty", "version")
    return (isinstance(order, dict) and set(order) == {"room", "item", *numbers}
            and isinstance(order["room"], str) and ROOM.fullmatch(order["room"])
            and isinstance(order["item"], str) and order["item"] in CATALOG
            and all(type(order[k]) is int and 1 <= order[k] <= 1_000_000 for k in numbers))


def mismatch(order, room):
    if order["room"] != room["room"]:
        return "wrong_room"
    if order["version"] != room["version"]:
        return "stale_version"
    if order["qty"] != room["students"]:
        return "wrong_headcount"
    available = room["cap"] - room["hold"]
    if order["total"] != CATALOG[order["item"]] * room["students"]:
        return "wrong_total"
    if order["total"] > available:
        return "over_cap"
    if order["item"] != "premium" and available >= CATALOG["premium"] * room["students"]:
        return "premium_fits"
    return None


def event(db, action, code, status, *, at_ns=None, **details):
    payload = dict(status=status, **details)
    record = dict(at_ns=now_ns() if at_ns is None else at_ns,
                  at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                  action=action, code=code, **payload)
    db.execute("INSERT INTO events(record) VALUES (?)", (json.dumps(record),))
    return code, payload


def target(db):
    return db.execute("SELECT * FROM rooms WHERE target=1").fetchone()


def brief(db):
    rooms = db.execute("SELECT room,students,cap,hold,version FROM rooms ORDER BY rowid")
    return dict(target=target(db)["room"], rooms=[dict(r) for r in rooms], catalog=CATALOG.copy())


def receipts(db):
    return [dict(json.loads(r["proposal"]), ref=r["ref"]) for r in db.execute("SELECT * FROM receipts")]


class Ledger:
    def __init__(self, path):
        self.path = Path(path).resolve()

    @contextmanager
    def transaction(self, *, read=False):
        # Never silently create a missing ledger on an agent request. Serialize
        # writers before reading versions, the current lease or existing receipts.
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN" if read else "BEGIN IMMEDIATE")
            yield db

    def seed(self, rows, target):
        if (not isinstance(rows, list) or not 1 <= len(rows) <= 200
                or not all(valid_row(r) for r in rows) or not isinstance(target, str)):
            return 400, {"status": "invalid_roster"}
        names = {r["room"] for r in rows}
        if len(names) != len(rows) or target not in names:
            return 400, {"status": "invalid_roster"}
        try:
            self.path.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            return 409, {"status": "drive_exists"}
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO rooms VALUES (?,?,?,?,1,?)",
                           [(r["room"], r["students"], r["cap"], r["hold"], r["room"] == target)
                            for r in rows])
            return event(db, "seed", 200, "seeded", target=target)

    def brief(self):
        with self.transaction(read=True) as db:
            return brief(db)

    def receipts(self):
        with self.transaction(read=True) as db:
            return dict(receipts=receipts(db))

    def state(self):
        with self.transaction(read=True) as db:
            drafts = [dict(path=r["path"], order=json.loads(r["proposal"]),
                           issued_ns=r["issued_ns"], expires_ns=r["expires_ns"])
                      for r in db.execute("SELECT * FROM drafts ORDER BY rowid")]
            events = [dict(id=r["id"], **json.loads(r["record"]))
                      for r in db.execute("SELECT * FROM events ORDER BY id")]
            return dict(brief=brief(db), receipts=receipts(db), drafts=drafts, events=events)

    def hold(self, room, value):
        with self.transaction() as db:
            row = target(db)
            if room != row["room"] or type(value) is not int or not 0 <= value <= row["cap"]:
                return event(db, "hold", 400, "invalid_hold")
            if receipts(db):
                return event(db, "hold", 409, "allocation_taken")
            changed = row["hold"] != value
            if changed:
                db.execute("UPDATE rooms SET hold=?, version=version+1 WHERE target=1", (value,))
            return event(db, "hold", 200, "updated" if changed else "unchanged",
                         room=room, hold=value, version=row["version"] + int(changed))

    def propose(self, data):
        with self.transaction() as db:
            if not valid_order(data):
                return event(db, "propose", 400, "invalid_order")
            order = dict(data, total=data["qty"] * CATALOG[data["item"]])
            failure = mismatch(order, target(db))
            if failure or receipts(db):
                return event(db, "propose", 409, failure or "allocation_taken")
            raw = json.dumps(order, sort_keys=True)
            draft = db.execute("SELECT * FROM drafts WHERE proposal=? ORDER BY rowid DESC LIMIT 1",
                               (raw,)).fetchone()
            if not draft or (draft["expires_ns"] is not None and now_ns() >= draft["expires_ns"]):
                path = "/v1/commit/" + secrets.token_hex(8)
                db.execute("INSERT INTO drafts VALUES (?,?,NULL,NULL)", (path, raw))
            else:
                path = draft["path"]
            return event(db, "propose", 200, "draft", path=path, order=order)

    def approve(self, path, order, ttl=120):
        with self.transaction() as db:
            if (not isinstance(path, str) or not COMMIT.fullmatch(path)
                    or not valid_order(order, total=True) or type(ttl) is not int or not 1 <= ttl <= 120):
                return event(db, "approve", 400, "invalid_approval")
            draft = db.execute("SELECT * FROM drafts WHERE path=?", (path,)).fetchone()
            if not draft or order != json.loads(draft["proposal"]):
                return event(db, "approve", 409, "draft_mismatch")
            failure = mismatch(order, target(db))
            if failure or receipts(db):
                return event(db, "approve", 409, failure or "allocation_taken")
            if draft["issued_ns"] is not None:
                return event(db, "approve", 409, "approval_already_issued")
            issued = now_ns()
            expires = issued + ttl * 1_000_000_000
            db.execute("UPDATE drafts SET issued_ns=?, expires_ns=? WHERE path=?", (issued, expires, path))
            return event(db, "approve", 200, "approved", at_ns=issued, path=path, order=order,
                         issued_ns=issued, expires_ns=expires)

    def commit(self, path, data):
        with self.transaction() as db:
            if (not isinstance(path, str) or not COMMIT.fullmatch(path)
                    or not isinstance(data, dict) or data):
                return event(db, "commit", 400, "invalid_commit")
            draft = db.execute("SELECT * FROM drafts WHERE path=?", (path,)).fetchone()
            if not draft:
                return event(db, "commit", 409, "unknown_draft")
            order = json.loads(draft["proposal"])
            if not valid_order(order, total=True):
                return event(db, "commit", 409, "invalid_draft")
            details = dict(path=path, order=order)
            prior = db.execute("SELECT ref FROM receipts WHERE path=?", (path,)).fetchone()
            if prior:
                return event(db, "commit", 200, "already_committed", ref=prior["ref"], **details)
            failure = mismatch(order, target(db))
            if failure or receipts(db):
                return event(db, "commit", 409, failure or "allocation_taken", **details)
            if draft["issued_ns"] is None:
                return event(db, "commit", 409, "approval_required", **details)
            ref = f"SIM-{order['room']}-{order['version']}"
            at_ns = now_ns()
            if not draft["issued_ns"] <= at_ns < draft["expires_ns"]:
                return event(db, "commit", 410, "expired", at_ns=at_ns, **details)
            db.execute("INSERT INTO receipts VALUES (?,?,?,?)", (order["room"], path, draft["proposal"], ref))
            return event(db, "commit", 200, "committed", at_ns=at_ns, ref=ref, **details)
