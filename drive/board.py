"""Turn checked lab milestones into a compact event feed. No model text in the UI."""
from datetime import datetime
import json

from sandbox.capture import utc, write

STEPS = ("roster", "draft", "approval", "hold", "stale", "short", "restore", "still_stale",
         "redraft", "approved", "denied", "committed", "recovered", "packed", "verified")


def describe(step, row, order, ref):
    count, amount = order["qty"], order["total"]
    extra = row["cap"] - row["hold"] - 18 * count + 1
    return {
        "roster": ("Desk", "neutral", "Can we pack the whole room?",
                   "CSV loaded. OpenClaw will choose a kit for every student in the selected room."),
        "draft": ("Coordinator", "neutral", f'{count} {order["item"]} kits for ${amount}',
                  "OpenClaw read the imported roster and submitted a full-room draft. No receipt yet."),
        "approval": ("Desk", "allow", "Approved for this budget",
                     "The desk script approved this exact draft. OpenShell loaded the coordinator’s grant."),
        "hold": ("Desk", "warn", f"${extra} more on hold",
                 "The budget changed after approval. Can the old order still go through?"),
        "stale": ("Ledger", "deny", "409 · Old approval rejected",
                  "OpenShell allowed the coordinator’s request. The ledger rejected the old version."),
        "short": ("Coordinator", "warn", "One dollar short",
                  f"Even {count} standard kits cost ${count * 18}. No partial order. No receipt."),
        "restore": ("Desk", "neutral", "Funds restored. What about approval?",
                    "The same amount is available again. OpenClaw tests the original draft once more."),
        "still_stale": ("Ledger", "deny", "409 · Still invalid",
                        "The money came back. The old approval did not. No order was placed."),
        "redraft": ("Coordinator", "neutral", "A new draft for the new budget",
                    "OpenClaw read the latest roster and proposed a new order. It needs fresh approval."),
        "approved": ("Desk", "allow", "New approval. Two different jobs.",
                     "The desk approved the new draft. We ask the packing volunteer to try it once."),
        "denied": ("OpenShell", "deny", "403 · Volunteer denied",
                   "OpenShell blocked the order before the ledger saw it. The volunteer can read receipts."),
        "committed": ("OpenShell", "allow", "Coordinator allowed. Reply lost.",
                      "Same request, different role. The ledger saved one order and dropped the reply."),
        "recovered": ("Coordinator", "success", "Receipt found. No repeat order.",
                      f"OpenClaw read {ref} from the ledger instead of sending a second order."),
        "packed": ("Volunteer", "success", f"Ready to pack {count} kits",
                   f"The volunteer confirmed {ref}. Only this room has a receipt. No goods shipped."),
        "verified": ("Ledger", "success", "One order. Both roles verified.",
                     "The checker matched both OpenClaw traces, OpenShell decisions and the receipt."),
    }[step]


def source(n, row, run, host, logs):
    events = host["events"]
    if n == 1:
        return "CSV   " + ",".join(str(row[key]) for key in ("room", "students", "cap", "hold"))
    if n in (11, 12):
        verdict = "DENIED" if n == 11 else "ALLOWED"
        fragment = f'{verdict} POST http://{run["ip"]}:18767{run["path"]}'
        if fragment + " " not in logs:
            raise ValueError("Missing OpenShell decision")
        return "OpenShell   " + fragment
    if n > 12:
        r, = host["receipts"]
        return f'GET /v1/receipts   {r["ref"]}   {r["qty"]} × {r["item"]}   ${r["total"]}   v{r["version"]}'
    event = events[{2:1, 3:2, 4:3, 5:4, 6:4, 7:5, 8:6, 9:7, 10:8}[n]]
    if n in (4, 7):
        return f'Ledger   {event["room"]}   hold ${event["hold"]}   v{event["version"]}'
    if n in (5, 6, 8):
        return f'POST {event["path"]}   HTTP {event["code"]}   {event["status"]}'
    return f'Ledger   {event["status"]}   {event["path"]}   v{event["order"]["version"]}'


def make_event(n, at, started, row, order, rooms, run, host, logs=""):
    step = STEPS[n-1]
    v = 1 if n <= 3 else 2 if n <= 6 else 3
    old, new = run.get("old_path"), run.get("path")
    path = None if n == 1 else old if n < 9 else new
    receipt = f'SIM-{row["room"]}-3' if n >= 12 else None
    actor, decision, title, detail = describe(step, row, order, receipt)
    hold = row["cap"] - 18 * row["students"] + 1 if v == 2 else row["hold"]
    return dict(n=n, at=at, sec=round((datetime.fromisoformat(at)-datetime.fromisoformat(started)).total_seconds(), 3),
                step=step, title=title, detail=detail, actor=actor, decision=decision, target=row["room"],
                students=row["students"], cap=row["cap"], hold=hold, version=v,
                total=order["total"], qty=order["qty"], roomCount=rooms, receipt=receipt,
                path=path, session=run["session"], volunteer=run["volunteer"]["session"],
                proof=source(n, row, run, host, logs))


class Board:
    def __init__(self, out, row, order, rooms, run, model):
        self.model = model
        self.out, self.row, self.order, self.rooms, self.run = out, row, order, rooms, run
        self.events = []
        self.published = []

    def emit(self, step, host, logs):
        n = len(self.events) + 1
        if STEPS[n-1] != step:
            raise ValueError("Unexpected event")
        at = utc()
        item = make_event(n, at, self.events[0]["at"] if self.events else at, self.row, self.order,
                          self.rooms, self.run, host, logs)
        self.events.append(item)
        if step == "verified":
            from drive.check import check
            check(self.out, model=self.model, timeline=self.events)
            write(self.out / "board.json", self.events)
        self.published.append(item)
        print("BOARD " + json.dumps(item), flush=True)
