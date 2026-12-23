"""Extract only product counts for released waves. Never publish the UCI input file."""
from collections import Counter, defaultdict
import csv
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import re

URL = "https://archive.ics.uci.edu/static/public/352/data.csv"
SHA = "a2f79bbdd4463df6db8a3f5a50b9c980ae8f645a370bf5e2c0d6097f9e817b05"
SPLITS = {"dev": ("2010-12-01", "2011-09-01"), "test": ("2011-09-01", "2011-12-01")}


def waves(path, split, cap=24):
    path = Path(path)
    if sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("Use the pinned UCI Online Retail CSV. Check its source before proceeding.")
    lo, hi = SPLITS[split]
    times, invalid, contents = {}, set(), defaultdict(Counter)
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            inv = row["InvoiceNo"]
            if not re.fullmatch(r"[0-9]{6}", inv):
                continue
            when = times.setdefault(inv, row["InvoiceDate"])
            sku = row["StockCode"]
            if (when != row["InvoiceDate"] or row["Country"] != "United Kingdom"
                    or not re.fullmatch(r"[0-9]{5}[A-Z]{0,2}", sku)
                    or not re.fullmatch(r"[1-9][0-9]*", row["Quantity"])
                    or Decimal(row["UnitPrice"]) <= 0):
                invalid.add(inv)
            else:
                contents[inv][sku] += int(row["Quantity"])
    days = defaultdict(list)
    for inv, when in times.items():
        if inv in invalid:
            continue
        t = datetime.strptime(when, "%m/%d/%Y %H:%M")
        day = t.date().isoformat()
        if lo <= day < hi and (cap is None or sum(contents[inv].values()) <= cap):
            days[day].append((t, inv))
    for day in sorted(days):
        orders = [dict(sorted(contents[inv].items())) for _, inv in sorted(days[day])]
        for i in range(0, len(orders), 12):
            yield day, i // 12 + 1, orders[i:i+12]
