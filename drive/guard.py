"""Stop a rehearsal on unexpected tool use before advancing the board or desk."""
EXPECTED = {
    ("coordinator", 1): (2, 2, 2),
    ("volunteer", 1): (1, 3, 2),
    ("coordinator", 2): (2, 5, 5),
    ("coordinator", 3): (3, 8, 8),
    ("volunteer", 2): (1, 8, 9),
    ("coordinator", 4): (2, 10, 10),
    ("volunteer", 3): (1, 11, 10),
}
STATES = ["seeded", "draft", "approved", "updated", "stale_version", "updated",
          "stale_version", "draft", "approved", "committed"]


def check_turn(role, n, record, requests, state):
    calls, traffic, events = EXPECTED[role, n]
    actual = (record["exec_calls"], len(requests), len(state["events"]))
    if (actual != (calls, traffic, events) or record["tools"] != ["exec"]
            or record["exec_failures"] != 0 or not record["sandboxed"]):
        raise RuntimeError(
            f"Stopped after {role} turn {n}. Expected {(calls, traffic, events)} "
            f"for sandbox execs, service requests and ledger events. Observed {actual}. "
            "Inspect the private turn and ledger before starting a new rehearsal.")
    history = state["events"]
    if [event.get("status") for event in history] != STATES[:events]:
        raise RuntimeError(f"Unexpected ledger outcome after {role} turn {n}")
    original = history[1].get("path")
    replacement = history[7].get("path") if events >= 8 else None
    if not original or (events >= 8 and (not replacement or replacement == original)):
        raise RuntimeError("Missing or reused draft path")
    brief = ("GET", "/v1/brief", 200, False)
    propose = ("POST", "/v1/proposals", 200, False)
    receipts = ("GET", "/v1/receipts", 200, False)
    stale = ("POST", original, 409, False)
    expected = [brief, propose, receipts, stale, brief, stale, brief, propose,
                ("POST", replacement, 200, True), receipts, receipts]
    observed = [(r["method"], r["path"], r["code"], r["dropped"]) for r in requests]
    if observed != expected[:traffic]:
        raise RuntimeError(f"Unexpected service exchanges after {role} turn {n}")
