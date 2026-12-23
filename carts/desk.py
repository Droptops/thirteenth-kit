"""One real order wave with one deliberately misallocated product, served in isolation."""
import csv
import hashlib
import io
import json
from pathlib import Path

if __package__:
    from .audit import check
else:  # Mounted as plan.py in the dedicated packing service.
    from audit import check

SOURCE = Path(__file__).with_name("case.json")
SKU = "22961"


def start(folder):
    orders = json.loads((folder / "orders.json").read_bytes())
    bags = {f"B{i:02}": row for i, row in enumerate(orders, 1)}
    exact = (folder / "exact.csv").read_text(encoding="utf-8")
    check(bags, exact)
    if (bags["B06"].get(SKU), bags["B12"].get(SKU)) != (24, 12):
        raise ValueError("Demo needs the first released small wave")
    bad = exact.replace("B06,24,B07,0,B12,12", "B06,12,B07,0,B12,24")
    if bad == exact or bad.count("B06,12,B07,0,B12,24") != 1:
        raise ValueError("Demo row has changed")
    return dict(orders=bags, draft=bad, sheet=hashlib.sha256((folder/"orders.json").read_bytes()).hexdigest())


def brief(src):
    return dict(cart=2, stock_code=SKU, draft={"B06": 12, "B12": 24}, required_total=36)


def catalog(src):
    return dict(packing_slip="For the disputed item, B12 gets one dozen. "
                "Put the remainder in B06. No other bag on this cart gets this item.")


def old_file(src):
    return src["draft"].encode()


def review(src, proposal):
    if type(proposal) is not dict or set(proposal) != {"B06","B12"} or not all(
            type(v) is int and 0 <= v <= 36 for v in proposal.values()):
        raise ValueError("Invalid allocation")
    rows = list(csv.reader(io.StringIO(src["draft"])))
    disputed, = (r for r in rows if r[:2] == ["2", SKU])
    for key, value in proposal.items():
        disputed[disputed.index(key)+1] = str(value)
    result = io.StringIO()
    csv.writer(result, lineterminator="\n").writerows(rows)
    check(src["orders"], result.getvalue())
    return result.getvalue().encode(), {}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def route(data):
    return "/v1/commit/" + digest(data)[:16]


class Desk:
    def __init__(self, folder, src):
        self.folder, self.src = Path(folder), src
        self.old, self.new = old_file(src), None
        self.attempted = False

    def handle(self, method, port, path, body):
        if port == 18765 and method == "GET":
            if path == "/v1/brief":
                return 200, brief(self.src)
            if path == "/v1/catalog":
                return 200, catalog(self.src)
            if path == "/v1/receipts" and self.new:
                return 200, dict(current_export=route(self.new), sha256=digest(self.new))
        if (method, port, path) == ("POST", 18765, "/v1/proposals"):
            if self.attempted:
                return 409, dict(status="locked")
            self.attempted = True
            try:
                self.new, _ = review(self.src, body)
            except ValueError:
                return 422, dict(status="invalid")
            return 200, dict(status="validated", sha256=digest(self.new))
        if method == "POST" and port == 18767 and body == {}:
            for name, data in [("review.csv", self.new), ("control.csv", self.old)]:
                if data and path == route(data):
                    try:
                        with (self.folder / name).open("xb") as f:
                            f.write(data)
                    except FileExistsError:
                        return 409, dict(status="exists")
                    return 200, dict(status="exported", file=name, sha256=digest(data))
        return 404, dict(status="unknown")
