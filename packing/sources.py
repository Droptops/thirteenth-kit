"""Run python packing/sources.py to compare public sources with the saved facts.

Use --write only to deliberately refresh the snapshot. No third-party packages.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPException
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen


SNAPSHOT = Path(__file__).with_name("sources.json")
SCHOOL = "Indian Bend Elementary School"
ID = "040593000482"
NCES = "https://nces.ed.gov/ccd/schoolsearch/school_detail.asp?ID=" + ID
LISTS = "https://indianbend.pvschools.net/our-school/about-our-school/welcome-back"
GRADES = ("Kindergarten", "First Grade", "Second Grade", "Third Grade")
UNITS = {
    "crayons": "box of 24 Crayola crayons",
    "dry_erase": "single Expo dry-erase marker, black, broad tip",
    "glue": "individual glue stick, Elmer's 0.21 oz for K and 1, unspecified for 2 and 3",
    "cases": "plastic pencil box, 9 x 6 x 3 as listed",
    "markers": "box of 10 markers",
    "colored": "box of 12 colored pencils",
}


class Page(HTMLParser):
    """Keep text, ordered headings, and list entries in memory."""

    def __init__(self):
        super().__init__()
        self.text = []
        self.blocks = []
        self.start = {}
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden = True
        if tag in ("h2", "li", "section", "title"):
            self.start[tag] = len(self.text)

    def handle_data(self, data):
        if not self.hidden:
            self.text.extend(data.split())

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = False
        if tag in self.start:
            begin = self.start.pop(tag)
            self.blocks.append((tag, "" if tag == "section" else " ".join(self.text[begin:])))


def fetch(url):
    request = Request(url, headers={"User-Agent": "ThirteenthKit-Reference/1.0"})
    try:
        with urlopen(request, timeout=20) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            contents = response.read().decode(charset, "replace")
    except (OSError, HTTPException) as error:
        raise OSError(f"Unable to read {url} ({error})") from error
    page = Page()
    page.feed(contents)
    page.close()
    return page


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return sha256(data).hexdigest()


def enrollment(page):
    text = " ".join(page.text)
    if f"School Name: {SCHOOL} NCES School ID: {ID}" not in text:
        raise ValueError("NCES school identity changed")
    tables = re.findall(
        r"Enrollment Characteristics \((\d{4}-\d{4}) school year\) Enrollment by Grade: "
        r"PK KG 1 2 3 4 5 6 Ungraded Students ((?:\d+ ){8}\d+) Enrollment by Gender:", text)
    if len(tables) != 1:
        raise ValueError("NCES enrollment year or grade table changed format")
    year, row = tables[0]
    counts = [int(n) for n in row.split()]
    if f"Total Students: {sum(counts)} " not in text:
        raise ValueError("NCES grade counts disagree with school total")
    return year, counts[1:5], digest([year, counts])


def supplies(page):
    items = {name: [] for name in UNITS}
    rows = {}
    active = None
    if not any(tag == "title" and SCHOOL in line for tag, line in page.blocks):
        raise ValueError("Supply page school identity changed")
    for tag, line in page.blocks:
        if tag in ("h2", "section"):
            active = line if line in GRADES else None
            if active:
                if active in rows:
                    raise ValueError(f"Duplicate heading for {active}")
                rows[active] = []
        elif tag == "li" and active:
            rows[active].append(line.lower().replace("\u2019", "'"))

    for index, grade in enumerate(GRADES):
        patterns = {
            "crayons": r"box(?:es)? of crayola crayons \(24-count\)",
            "dry_erase": r"black broad tip expo dry erase markers",
            "glue": r"elmer's glue sticks \(0\.21 oz\)" if index < 2 else r"glue sticks",
            "cases": r"plastic pencil box \(9x6x3\)",
            "markers": r"box(?:es)? of markers \(10-count\)",
            "colored": r"box(?:es)? of colored pencils \(12-count\)",
        }
        found = {}
        for line in rows.get(grade, []):
            if not re.search(r"crayon|marker|glue|pencil box|colored pencil", line):
                continue
            for key, pattern in patterns.items():
                match = re.fullmatch(r"([1-9]\d*) " + pattern, line)
                if match and key not in found:
                    found[key] = int(match[1])
                    break
            else:
                raise ValueError(f"Review changed unit or duplicate entry in {grade}")
        for key in items:
            if key not in found and key not in ("markers", "colored"):
                raise ValueError(f"Missing {key} in {grade}")
            items[key].append(found.get(key, 0))
    return items, digest(rows)


def snapshot():
    year, counts, school_hash = enrollment(fetch(NCES))
    items, list_hash = supplies(fetch(LISTS))
    return {
        "enrollment": counts,
        "items": items,
        "grades": ["K", "1", "2", "3"],
        "units": UNITS,
        "school": SCHOOL,
        "retrieved_utc": datetime.now(timezone.utc).date().isoformat(),
        "nces": {
            "url": NCES, "year": year, "school_id": ID,
            "selection": "Enrollment Characteristics year and KG through 3 from the grade table",
            "year_and_full_grade_row_sha256": school_hash,
        },
        "supplies": {
            "url": LISTS, "year": None,
            "selection": "Undated K through 3 grade headings (h2) and list entries (li). Leading quantities per pupil. Zero means absent from that grade list.",
            "normalized_grade_lists_sha256": list_hash,
        },
        "scope": "Planning example using historical enrollment and six selected supply groups. Confirm current quantities before packing.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="replace sources.json with live facts")
    args = parser.parse_args()
    try:
        live = snapshot()
        if args.write:
            SNAPSHOT.write_text(json.dumps(live, indent=2) + "\n", encoding="utf-8")
            print("Saved sources.json")
        else:
            saved = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                raise ValueError("Snapshot must be a JSON object")
            changed = [key for key in sorted(set(saved) | set(live))
                       if key != "retrieved_utc" and
                       (key not in saved or key not in live or digest(saved[key]) != digest(live[key]))]
            if changed:
                print("Source drift. Snapshot preserved.", file=sys.stderr)
                for key in changed:
                    print(f"{key}  saved={saved.get(key)}  live={live.get(key)}", file=sys.stderr)
                return 1
            print("Live NCES and school facts match sources.json")
        print(f"{SCHOOL}  {live['nces']['year']}  K-3 total {sum(live['enrollment'])}")
        return 0
    except (OSError, ValueError) as error:
        print(f"Could not verify sources. {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
