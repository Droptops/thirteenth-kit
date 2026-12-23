"""Validate a released cart wave against the original orders."""
import csv
import io
import re

_HEADER = ["Cart", "SKU", "Pick"] + [x for i in range(1, 5) for x in (f"Bag{i}", f"Qty{i}")]
_BAG = re.compile(r"B(?:0[1-9]|1[0-2])\Z", re.ASCII)
_SKU = re.compile(r"[A-Z0-9]{1,16}\Z", re.ASCII)
_INTEGER = re.compile(r"(?:0|[1-9][0-9]*)\Z", re.ASCII)


def _number(cell):
    if not _INTEGER.fullmatch(cell):
        raise ValueError("noncanonical integer")
    return int(cell)


def check(orders, csv_text):
    """Return row, unit and order counts, or raise ValueError on any mismatch."""
    if type(orders) is not dict or not 1 <= len(orders) <= 12 or type(csv_text) is not str:
        raise ValueError("invalid input")
    for bag, items in orders.items():
        if type(bag) is not str or not _BAG.fullmatch(bag) or type(items) is not dict or not items:
            raise ValueError("invalid order")
        total = 0
        for sku, qty in items.items():
            if type(sku) is not str or not _SKU.fullmatch(sku) or type(qty) is not int or qty <= 0:
                raise ValueError("invalid order item")
            total += qty
        if total > 1_000_000:
            raise ValueError("order too large")

    try:
        csv_text.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError("invalid UTF-8 text") from exc

    carts = {}
    rows = units = 0
    try:
        reader = csv.reader(io.StringIO(csv_text, newline=""), strict=True)
        if next(reader, None) != _HEADER:
            raise ValueError("invalid header")
        for row in reader:
            if len(row) != len(_HEADER):
                raise ValueError("invalid row shape")
            cart, sku, pick = _number(row[0]), row[1], _number(row[2])
            if cart < 1 or not _SKU.fullmatch(sku) or pick < 1:
                raise ValueError("invalid row")
            bags = tuple(row[3::2])
            quantities = tuple(_number(x) for x in row[4::2])
            if sum(quantities) != pick:
                raise ValueError("pick does not match quantities")
            if any((not bag and qty) or (bag and bag not in orders) for bag, qty in zip(bags, quantities)):
                raise ValueError("invalid seat")
            if any(not bags[i] and bags[i + 1] for i in range(3)):
                raise ValueError("empty seat before occupied seat")
            state = carts.setdefault(cart, {"bags": bags, "skus": {}})
            if state["bags"] != bags or sku in state["skus"]:
                raise ValueError("inconsistent cart or duplicate SKU")
            state["skus"][sku] = quantities
            rows += 1
            units += pick
    except (csv.Error, UnicodeError) as exc:
        raise ValueError("invalid CSV") from exc

    count = (len(orders) + 3) // 4
    if set(carts) != set(range(1, count + 1)):
        raise ValueError("invalid cart sequence")
    placed = []
    for cart in range(1, count + 1):
        state = carts[cart]
        bags = state["bags"]
        expected_count = min(4, len(orders) - 4 * (cart - 1))
        if sum(bool(b) for b in bags) != expected_count:
            raise ValueError("invalid cart size")
        placed.extend(b for b in bags if b)
        expected_skus = {sku for bag in bags if bag for sku in orders[bag]}
        if set(state["skus"]) != expected_skus:
            raise ValueError("missing or extra SKU")
        for sku, quantities in state["skus"].items():
            if quantities != tuple(orders[bag].get(sku, 0) if bag else 0 for bag in bags):
                raise ValueError("incorrect bag quantities")
    if len(set(placed)) != len(orders) or set(placed) != set(orders):
        raise ValueError("bags missing or repeated")
    if len(orders) < 12 and placed != sorted(orders):
        raise ValueError("bags not in FIFO order")
    return {"rows": rows, "units": units, "orders": len(orders)}
