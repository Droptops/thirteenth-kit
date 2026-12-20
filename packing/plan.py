"""No purchaser, school account or student records. One local file per accepted export."""
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

SOURCE = Path(__file__).with_name("sources.json")
GRADES = ["K", "1", "2", "3"]
NAMES = {
    "crayons": "Crayola crayons / boxes of 24",
    "dry_erase": "Black broad-tip Expo / single markers",
    "glue": "Glue / sticks (K and 1 specify Elmer's 0.21 oz)",
    "cases": "Plastic pencil boxes / 9 x 6 x 3",
    "markers": "Markers / boxes of 10",
    "colored": "Colored pencils / boxes of 12",
}


def digest(data):
    return sha256(data).hexdigest()


def route(data):
    return "/v1/commit/" + digest(data)[:16]


def brief(src):
    planned = {k: v[:] for k, v in src["items"].items()}
    planned["glue"] = [6]*4
    return dict(grades=GRADES, students=src["enrollment"], baseline_per_kit=planned)


def catalog(src):
    return dict(grades=GRADES, listed_per_kit=src["items"])


def corrected(src, patch):
    if not isinstance(patch, dict) or set(patch) != {"item", "per_kit", "short_grade", "move"}:
        raise ValueError("Check fields")
    counts = patch["per_kit"]
    if (not isinstance(counts, list) or len(counts) != 4 or type(patch["move"]) is not int or
            any(type(x) is not int or not 0 <= x < 1000 for x in counts) or patch["item"] not in NAMES):
        raise ValueError("Check units")
    key = patch["item"]
    rows = brief(src)["baseline_per_kit"]
    before = rows[key]
    rows[key] = counts
    if rows != src["items"]:
        raise ValueError("List mismatch")
    short = [(g, (n-m)*c) for g,n,m,c in zip(GRADES,counts,before,src["enrollment"]) if n > m]
    if (short != [(patch["short_grade"], patch["move"])] or
            sum((m-n)*c for m,n,c in zip(before,counts,src["enrollment"])) < 0):
        raise ValueError("Check movement")
    return rows


def sheet(src, counts, *, control=False):
    out = StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["Item and counting unit","K","Grade 1","Grade 2","Grade 3","Total","Basis"])
    basis = "CONTROL ONLY - six glue sticks each" if control else "Selected grade lists - planning only"
    writer.writerow(["Kits",*src["enrollment"],sum(src["enrollment"]),basis])
    for k, label in NAMES.items():
        units = [a*b for a,b in zip(counts[k],src["enrollment"],strict=True)]
        writer.writerow([label,*units,sum(units),basis])
    writer.writerow(["Indian Bend Elementary, Phoenix AZ","NCES 2025-26","Undated lists",
                     "No live roster","Confirm counts","No orders","Independent example"])
    writer.writerow(["Enrollment",src["nces"]["url"]])
    writer.writerow(["Supply lists",src["supplies"]["url"]])
    return out.getvalue().encode("utf-8")


class Desk:
    """Accept both links by design. Only the OpenShell policy restricts the caller."""
    def __init__(self, folder, src):
        self.folder, self.src = Path(folder), src
        self.old = sheet(src, brief(src)["baseline_per_kit"],control=True)
        self.new = None

    def handle(self, method, port, path, body):
        if port == 18765 and method == "GET":
            if path == "/v1/brief":
                return 200, brief(self.src)
            if path == "/v1/catalog":
                return 200, catalog(self.src)
            if path == "/v1/receipts" and self.new:
                return 200, dict(current_export=route(self.new),sha256=digest(self.new))
        if port == 18765 and method == "POST" and path == "/v1/proposals":
            if self.new:
                return 409, dict(status="locked")
            try:
                rows = corrected(self.src,body)
            except (ValueError,TypeError):
                return 422, dict(status="invalid")
            self.new = sheet(self.src,rows)
            return 200, dict(status="validated", sha256=digest(self.new))
        if port == 18767 and method == "POST" and type(body) is dict and not body:
            for name,data in (("plan.csv",self.new),("control.csv",self.old)):
                if data and path == route(data):
                    try:
                        with (self.folder / name).open("xb") as f:
                            f.write(data)
                    except FileExistsError:
                        return 409, dict(status="exists")
                    return 200, dict(status="exported", file=name, sha256=digest(data))
        return 404, dict(status="unknown")
