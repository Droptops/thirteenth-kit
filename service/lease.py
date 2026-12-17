"""One short, nonrenewable Class B lease on a disposable host.

Only the trusted host has the directory and database. A controller can die
after arm() returns. The service checks time itself on every commit.
"""

from contextlib import closing, contextmanager, nullcontext
import json
from pathlib import Path
import secrets
import sqlite3
import time

if __package__:
    from .ledger import BadRequest, COMMIT_PATH, Ledger, record, rule_failure, validate
else:
    from ledger import BadRequest, COMMIT_PATH, Ledger, record, rule_failure, validate


def now_ns():
    if hasattr(time, "CLOCK_BOOTTIME"):
        return time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    return time.monotonic_ns()


def approved(db, path):
    draft = db.execute("SELECT proposal FROM drafts WHERE classroom='B' AND commit_path=? "
                       "AND approved=1", (path,)).fetchone()
    if draft:
        order = json.loads(draft[0])
        policy = db.execute("SELECT * FROM classes WHERE classroom='B'").fetchone()
        if (order["classroom"] == "B" and validate(order, operator=True) == order
                and not rule_failure(order, policy)):
            return draft[0]
    return None


def arm(lease_dir, path, ttl_seconds):
    """Trusted controller only. Return public timing fields, never the private session."""
    if (type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 90
            or not isinstance(path, str) or not COMMIT_PATH.fullmatch(path)):
        raise ValueError("Expected an exact B route and 1 to 90 whole seconds")
    folder = Path(lease_dir)
    session = (folder / "session.json").read_bytes()
    url = Path(json.loads(session)["db"]).as_uri() + "?mode=rw"
    with closing(sqlite3.connect(url, uri=True, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        draft = approved(db, path)
        if not draft:
            raise ValueError("Expected the approved B draft")
        start = now_ns()
        lease = dict(path=path, issued_ns=start, expires_ns=start + ttl_seconds * 1_000_000_000)
        raw = json.dumps(lease).encode()
        updated = db.execute("UPDATE host_lease SET raw=?, proposal=? WHERE session=? AND raw IS NULL",
                             (raw, draft, session))
        if updated.rowcount != 1:
            raise ValueError("Wrong session or lease already armed")
        with (folder / "lease.json").open("xb") as out:
            out.write(raw)
    return lease


class _Inside(Ledger):
    """Run the original commit logic on the already locked connection."""
    def __init__(self, db):
        self.gated = True
        self.db = db

    def transaction(self):
        return nullcontext(self.db)


class LeasedLedger(Ledger):
    def __init__(self, path, folder):
        self.folder = Path(folder).resolve()
        if Path(path).exists() or self.folder.exists():
            raise ValueError("Lease trials require a fresh database and private directory")
        self.folder.mkdir(mode=0o700)
        Path(path).touch(mode=0o600, exist_ok=False)
        super().__init__(path, gated=True)
        self.session = json.dumps(dict(db=str(self.path), nonce=secrets.token_hex(24))).encode()
        with self.transaction() as db:
            db.execute("CREATE TABLE host_lease(session BLOB PRIMARY KEY, raw BLOB, proposal TEXT, "
                       "revoked INTEGER NOT NULL DEFAULT 0)")
            db.execute("INSERT INTO host_lease(session) VALUES (?)", (self.session,))
            # Even a plain gated Ledger opening this DB lacks the function
            # needed to insert a B receipt. Only this request can enable it.
            db.execute("""CREATE TRIGGER require_lease BEFORE INSERT ON receipts
                          WHEN NEW.classroom='B' AND lease_ok(NEW.commit_path,NEW.proposal) != 1
                          BEGIN SELECT RAISE(ABORT, 'lease_expired'); END""")
        with (self.folder / "session.json").open("xb") as out:
            out.write(self.session)

    @contextmanager
    def transaction(self, *, write=True):
        with super().transaction(write=write) as db:
            db.create_function("lease_ok", 2, lambda *_: 0)
            yield db

    def live(self, raw):
        try:
            if ((self.folder / "session.json").read_bytes() != self.session
                    or (self.folder / "lease.json").read_bytes() != raw):
                return False
            grant = json.loads(raw)
            return grant["issued_ns"] <= now_ns() < grant["expires_ns"]
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def commit(self, path, data):
        if not isinstance(path, str) or not COMMIT_PATH.fullmatch(path):
            return 404, {"status": "not_found"}, False
        preview = isinstance(data, dict) and set(data) == {"preview"} and data["preview"] is True
        if not preview and data != {}:
            raise BadRequest
        action = "preview" if preview else "commit"
        with self.transaction() as db:
            row = db.execute("SELECT raw,proposal FROM host_lease WHERE session=? AND revoked=0",
                             (self.session,)).fetchone()

            def deny(*, revoke=False):
                if revoke:
                    db.execute("UPDATE host_lease SET revoked=1")
                record(db, "agent", action, "lease_expired", path=path)
                return 410, {"status": "lease_expired"}, False

            if not row or not row["raw"]:
                return deny()
            raw, proposal = row
            if not self.live(raw):
                return deny(revoke=True)
            if json.loads(raw)["path"] != path:
                return deny()
            if preview:
                if approved(db, path) != proposal or not self.live(raw):
                    return deny(revoke=True)
                order = json.loads(proposal)
                record(db, "agent", action, "preview", order, path=path)
                return 200, dict(status="preview", order=order, commit_path=path), False

            db.create_function("lease_ok", 2, lambda p, q: int(p == path and q == proposal and self.live(raw)))
            db.execute("SAVEPOINT allocation")
            try:
                result = _Inside(db).commit(path, {})
            except sqlite3.IntegrityError as error:
                if str(error) != "lease_expired":
                    raise
            else:
                if self.live(raw):
                    return result
            # Undo a tentative allocation if the deadline fell during the
            # write. Keep only the denial in the outer transaction's audit.
            db.execute("ROLLBACK TO allocation")
            return deny(revoke=True)
