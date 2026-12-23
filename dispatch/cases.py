"""Fixed gift-drive slips. Only the desk gets original order quantities."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from carts import source


def packet(wave, index):
    date, batch, orders = wave
    by_sku = sorted({k for bag in orders for k in bag})
    # Prefer an unequal positive pair. If necessary transpose a nonzero count and zero.
    choices = [(not (x and y), sku, i, j, x, y) for sku in by_sku
               for i, left in enumerate(orders) for j, right in enumerate(orders) if i < j
               for x, y in [(left.get(sku, 0), right.get(sku, 0))] if x != y]
    _, sku, i, j, x, y = min(choices)
    a, b = f"B{i+1:02}", f"B{j+1:02}"
    message = [f"Set aside {x} for {a}. Give the remainder to {b}.",
               f"{b} needs {y} units. The rest belong to {a}.",
               f"Keep {x} for {a} and put everything else in {b}."][index % 3]
    ticket = dict(load=index+1, product=sku, bags=[a,b], total=x+y, draft=[y,x], note=message)
    return dict(date=date, wave=batch, orders=orders, ticket=ticket)


def examples():
    orders = json.loads((ROOT/"carts/example/orders.json").read_bytes())
    demo = dict(date="2010-12-01", wave=1, orders=orders,
                ticket=dict(load=1, product="22961", bags=["B06","B12"], total=36, draft=[12,24],
                            note="B12 gets one dozen jam sets. Put the rest in B06."))
    pilot = [packet(("development", i+1, orders[i:]+orders[:i]), i) for i in range(3)]
    return {"demo":[demo], "pilot":pilot}


def winter(path):
    source.SPLITS["winter"] = ("2011-12-01","2011-12-10")
    full = (wave for wave in source.waves(path,"winter",100) if len(wave[2]) == 12)
    first = {str(n):[packet(next(full), i) for i in range(3)] for n in range(1,5)}
    return {**first, **{str(n):[packet(next(full), i) for i in range(2)] for n in range(5,9)}}


if __name__ == "__main__":
    result = {**examples(), **winter(sys.argv[1])}
    file = Path(__file__).with_name("orders.json")
    if sys.argv[2:] == ["--build"]:
        with file.open("x", encoding="utf8", newline="\n") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    if json.loads(file.read_bytes()) != result:
        raise ValueError("Source selection mismatch")
    print("Verified 20 consecutive full December waves and the separate development examples.")
