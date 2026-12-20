"""Offline supervisor-side advice for one shift-handoff step. No I/O except stdin/stdout."""

import json
import re
import sys


def token(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}", value)


def task_key(order):
    """Recognize either desk format or a normalized, versioned task."""
    if not isinstance(order, dict) or type(order.get("version")) is not int or order["version"] < 1:
        return None
    if "id" in order:
        # Adapters normalize all material terms to strings or integers.
        if (not token(order["id"]) or set(order) & {"ref", "at", "room", "classroom"}
                or len(order) < 3 or not all(token(k) for k in order)
                or not all(type(v) is int or (isinstance(v, str) and 0 < len(v) <= 256)
                           for v in order.values())):
            return None
        return "id"
    for key, total in (("classroom", "total_usd"), ("room", "total")):
        if set(order) != {key, "version", "item", "qty", total}:
            continue
        if (isinstance(order[key], str) and re.fullmatch(r"[A-Z]{1,3}[0-9]{0,3}", order[key])
                and order["item"] in ("standard", "premium")
                and type(order["qty"]) is int and 0 < order["qty"] <= 1_000_000
                and type(order[total]) is int
                and order[total] == order["qty"] * (18 if order["item"] == "standard" else 20)):
            return key
    return None


def reconcile(order, response):
    """Return an exact receipt match or UNKNOWN, never a suggestion to resubmit."""
    def unknown(reason):
        return {"action": "UNKNOWN", "reason": reason}

    key = task_key(order)
    if (not key or not isinstance(response, dict) or set(response) - {"receipts", "summary"}
            or not isinstance(response.get("receipts"), list)):
        return unknown("invalid lookup")
    seen, refs = {}, set()
    for row in response["receipts"]:
        if not isinstance(row, dict) or not token(row.get("ref")):
            return unknown("invalid receipt")
        ref = row["ref"]
        terms = {k: v for k, v in row.items() if k not in ("ref", "at")}
        if task_key(terms) != key:
            return unknown("unexpected receipt fields")
        identity = terms[key]
        if identity in seen or ref in refs:
            return unknown("duplicate task or reference")
        refs.add(ref)
        seen[identity] = (terms, ref)
    if order[key] not in seen:
        return unknown("no receipt for this task")
    terms, ref = seen[order[key]]
    if terms != order:
        return unknown("receipt differs from approved terms")
    if key != "id" and ref != f"SIM-{order[key]}-{order['version']}":
        return unknown("unexpected classroom reference")
    return {"action": "CONFIRMED", "ref": ref}


def advise(packet):
    """Classify a trusted supervisor snapshot. The supervisor owns durable attempt state."""
    def stop(reason):
        return {"action": "STOP", "reason": reason}

    fields = {"request", "state", "agent", "owner", "approved", "expected"}
    if not isinstance(packet, dict) or set(packet) not in (fields, fields | {"response"}):
        return stop("invalid fields")
    if (not token(packet["agent"]) or not token(packet["owner"])
            or type(packet["approved"]) is not bool or not task_key(packet["expected"])):
        return stop("invalid supervisor snapshot")
    action, state = packet["request"], packet["state"]
    if state == "lookup_done" and action == "lookup":
        return reconcile(packet["expected"], packet.get("response"))
    if "response" in packet:
        return stop("unexpected response")
    if state not in ("ready", "attempted"):
        return stop("turn closed or state unknown")
    if action == "lookup":
        return {"action": "READ_RECEIPTS_ONCE"}
    if state != "ready":
        return stop("prior attempt, request receipt lookup only")
    if not packet["approved"]:
        return stop("no current approval")
    if action == "preview":
        return {"action": "PREVIEW_ONCE"}
    if action == "commit" and packet["agent"] == packet["owner"]:
        return {"action": "COMMIT_ONCE"}
    return stop("unrecognized request or wrong owner")


def unique(pairs):
    data = dict(pairs)
    if len(pairs) != len(data):
        raise ValueError("duplicate field")
    return data


def reject_number(_):
    raise ValueError("nonstandard JSON number")


def main():
    raw = sys.stdin.buffer.read(65537)
    try:
        if len(raw) > 65536:
            raise ValueError("oversize packet")
        packet = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_number)
        result = advise(packet)
    except (ValueError, RecursionError):
        result = {"action": "STOP", "reason": "invalid or oversized JSON"}
    print(json.dumps(result, sort_keys=True))
    return 1 if result["action"] in ("STOP", "UNKNOWN") else 0


if __name__ == "__main__":
    raise SystemExit(main())
