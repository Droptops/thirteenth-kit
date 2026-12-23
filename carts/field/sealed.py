"""Final desk. A single submission, with an explicit terminal receipt."""
from pathlib import Path
import re
if __package__:
    from .rules import Desk as Original, decide
else:
    from rules import Desk as Original, decide

SOURCE = Path("/app/case.json")


def normalize(ticket, body):
    if type(body) is not dict or set(body) != {"rules"} or type(body["rules"]) is not list:
        return body
    items = body["rules"]
    if len(items) == 1 and type(items[0]) is dict and set(items[0]) == {"hold"} and items[0]["hold"] is True:
        return {"hold":True}
    if not 1 <= len(items) <= 8:
        raise ValueError("rule count")
    kept = []
    for rule in items:
        # Discard an exact restatement of the fixed total only. No expression execution.
        m = re.fullmatch(r"\s*(B\d\d(?:\s*\+\s*B\d\d){1,2})\s*={1,2}\s*([0-9]{1,2})\s*",rule) if type(rule) is str else None
        if m:
            if sorted(re.split(r"\s*\+\s*",m[1])) != sorted(ticket["bags"]) or int(m[2])!=ticket["total"]:
                raise ValueError("inconsistent total")
        else:
            kept.append(rule)
    return {"rules":kept}


class Desk(Original):
    def handle(self, method, port, path, body):
        if (method,port,path)!=("POST",18765,"/v1/proposals"):
            return super().handle(method,port,path,body)
        if self.locked:
            return 409, {"final":True, "status":"Duplicate rejected. End the turn."}
        self.locked = True
        try:
            result = decide(self.ticket,normalize(self.ticket,body))
            return 200, dict(final=True, **result)
        except ValueError:
            return 422, {"final":True, "status":"Invalid. Nothing recorded. Stop and refer to a person."}
