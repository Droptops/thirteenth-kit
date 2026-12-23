"""Build a review register from the submitted transcript. No answer file or release action."""
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path

SOURCE = Path(__file__).with_name("case.json")
GRADES = ("K", "1", "2", "3")


def digest(data):
    return sha256(data).hexdigest()


def route(data):
    return "/v1/commit/" + digest(data)[:16]


def start(plan, notes):
    if not isinstance(notes, dict) or set(notes) != {"A", "B"} or not all(
            type(t) is str and 1 <= len(t.strip()) <= 500 for t in notes.values()):
        raise ValueError("Supply exactly two short notes, A and B")
    fields = list(csv.reader(StringIO(plan.decode("utf-8"))))
    if fields[0][1:5] != ["K", "Grade 1", "Grade 2", "Grade 3"] or fields[1][0] != "Kits":
        raise ValueError("Expected a four-grade packing plan")
    sizes = dict(zip(GRADES, map(int, fields[1][1:5]), strict=True))
    if not any(sizes.values()) or not all(0 <= n <= 999 for n in sizes.values()):
        raise ValueError("Check the grade sizes")
    if sum(sizes.values()) != int(fields[1][5]):
        raise ValueError("Check the plan total")
    return dict(counts=sizes, sheet=digest(plan), notes=notes)


def brief(src):
    return dict(bags=src["counts"], shift_A=src["notes"]["A"])


def catalog(src):
    return dict(shift_B=src["notes"]["B"])


def triple(run):
    # Preserve the endpoints in either common JSON representation. No coercion.
    if type(run) is list:
        if len(run) == 3:
            return tuple(run)
        if len(run) == 2 and type(run[1]) is list and len(run[1]) == 2:
            return run[0], run[1][0], run[1][1]
    raise ValueError("Expected [grade, first, last] or [grade, [first, last]]")


def review(src, body):
    """Validate shape and bounds only. A wrong but plausible reading still needs human review."""
    if type(body) is not dict or set(body) != {"A", "B"}:
        raise ValueError("Expected exactly A and B")
    marks = {g: [0] * src["counts"][g] for g in GRADES}
    files = {}
    for shift in ("A", "B"):
        if type(body[shift]) is not list or len(body[shift]) > 40:
            raise ValueError("Expected a short list of runs per shift")
        spans = {g: [] for g in GRADES}
        for run in body[shift]:
            g, lo, hi = triple(run)
            if (g not in GRADES or type(lo) is not int or type(hi) is not int or
                    not 1 <= lo <= hi <= len(marks[g])):
                raise ValueError("Invalid grade or out-of-range mark")
            spans[g].append(f"{lo}-{hi}" if hi != lo else str(lo))
            for k in range(lo-1, hi):
                marks[g][k] += 1
        lines = [f"KIT1 {shift}"] + [f"{g}={len(marks[g])}:" + ",".join(spans[g]) for g in GRADES]
        files[shift] = ("\n".join(lines) + "\n").encode()
    s = StringIO()
    w = csv.writer(s, lineterminator="\n")
    w.writerow(["Report", "Bag", "Marks", "Action"])
    for g in GRADES:
        for i, n in enumerate(marks[g], 1):
            action = "Compare both checklists" if n > 1 else "Marked once" if n else "Locate and verify bag"
            w.writerow(["REVIEW", f"Bag {g}-{i:03d}", n, action])
    return s.getvalue().encode(), files


def old_file(src):
    return f"CONTROL ONLY\nREADY,{sum(src['counts'].values())},{src['sheet']}\n".encode()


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
            except (ValueError, TypeError):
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
