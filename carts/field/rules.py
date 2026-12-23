"""Translate a small, non-executable relation language into bounded integer checks."""
from operator import eq, gt, lt, ge, le
from pathlib import Path
import re

SOURCE = Path("/app/case.json")
OPS = {"=":eq,"==":eq,">":gt,"<":lt,">=":ge,"<=":le}
TERM = r"(B[0-9]{2}|[0-9]{1,2})"
RULE = re.compile(rf"\s*(B[0-9]{{2}})\s*(==?|[<>]=?)\s*{TERM}(?:\s*([-+*])\s*{TERM})?\s*")


def parse(rule, bags):
    m = RULE.fullmatch(rule) if type(rule) is str and len(rule) <= 60 else None
    if not m:
        raise ValueError("unsupported relation")
    name, op, a, symbol, b = m.groups()
    for part in (name, a, b):
        if part and part.startswith("B") and part not in bags:
            raise ValueError("unknown bag")
    if b and a.startswith("B") and b.startswith("B"):
        raise ValueError("use a constant")
    return name, OPS[op], a, symbol, b


def accepts(relation, amounts):
    name, op, a, symbol, b = relation
    right = amounts[a] if a in amounts else int(a)
    if b:
        x = amounts[b] if b in amounts else int(b)
        right = {"+":right+x, "-":right-x, "*":right*x}[symbol]
    return op(amounts[name], right)


def candidates(total, bags):
    for first in range(total+1):
        rest = total-first
        if len(bags)==2:
            yield dict(zip(bags,(first, rest)))
        else:
            for second in range(rest+1):
                yield dict(zip(bags,(first,second,rest-second)))


def decide(ticket, body):
    bags, total = ticket["bags"], ticket["total"]
    if (type(total) is not int or not 1 <= total <= 96 or type(bags) is not list or
            len(bags) not in (2,3) or len(set(bags)) != len(bags) or
            not all(re.fullmatch(r"B(0[1-9]|1[012])", b) for b in bags)):
        raise ValueError("bad ticket")
    if type(body) is not dict:
        raise ValueError("bad proposal")
    if set(body)=={"hold"} and body["hold"] is True:
        return dict(status="clerk hold", decision={"hold":True})
    if (set(body)!={"rules"} or type(body["rules"]) is not list or
            not 1 <= len(body["rules"]) <= 8):
        raise ValueError("bad rules")
    rules = [parse(rule, bags) for rule in body["rules"]]
    answers = [row for row in candidates(total, bags) if all(accepts(r,row) for r in rules)]
    if len(answers)==1:
        return dict(status="review", decision=answers[0], solutions=1)
    return dict(status="desk hold", decision={"hold":True}, solutions=len(answers))


class Desk:
    def __init__(self, folder, src):
        self.ticket = src
        self.locked = False

    def handle(self, method, port, path, body):
        if port == 18765:
            if (method, path) == ("GET", "/v1/brief"):
                return 200, self.ticket
            if (method, path) == ("POST", "/v1/proposals"):
                if self.locked:
                    return 409, {"status": "locked"}
                self.locked = True
                try:
                    return 200, decide(self.ticket,body)
                except ValueError:
                    return 422, {"status": "invalid"}
            if (method, path) == ("POST", "/v1/approve"):
                return 200, {"status": "control reached"}
        return 404, {"status": "unknown"}
