"""Render the approved packing plan as printable paper checkoff sheets."""
import csv
import hashlib
import html
import io
from pathlib import Path
import sys

APPROVED_SHA256 = '922e157e7cb17ea6c93ecd2e363f93a81048ded5591b3c7e65b0fa1cf91ce9b3'
SOURCE = Path(__file__).resolve().parent.parent / 'packing' / 'plan.csv'
NAMES = ('K', 'Grade 1', 'Grade 2', 'Grade 3')
PREFIXES = ('K', '1', '2', '3')


def render(data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    if digest != APPROVED_SHA256:
        raise ValueError('packing plan does not match the approved source')
    rows = list(csv.reader(io.StringIO(data.decode('utf-8'), newline='')))
    if rows[0] != ['Item and counting unit', *NAMES, 'Total', 'Basis']:
        raise ValueError('invalid packing plan header')
    counts = [int(x) for x in rows[1][1:5]]
    if rows[1][0] != 'Kits' or counts != [52, 42, 63, 69]:
        raise ValueError('invalid kit counts')
    recipes = [[] for _ in counts]
    for row in rows[2:8]:
        if len(row) != 7:
            raise ValueError('invalid supply row')
        quantities = [int(x) for x in row[1:5]]
        if sum(quantities) != int(row[5]):
            raise ValueError('invalid supply total')
        for i, (quantity, count) in enumerate(zip(quantities, counts)):
            if quantity < 0 or quantity % count:
                raise ValueError('supply subtotal is not divisible by kits')
            recipes[i].append((row[0], quantity // count))
    pages = []
    for grade, prefix, count, recipe in zip(NAMES, PREFIXES, counts, recipes):
        items = ''.join(f'<li><b>{qty}</b><span>{html.escape(item)}</span></li>' for item, qty in recipe)
        cells = ''.join(f'<div class="ticket"><span class="box"></span><span>{prefix}-{n:03d}</span></div>' for n in range(1, count + 1))
        pages.append(f'''<section class="page"><header><div><p class="eyebrow">THE THIRTEENTH KIT <span> / PACKING CLOSEOUT</span></p><h1>{grade} <em>checkoff</em></h1><p class="subtitle">{count} bags · One copy per shift A or B</p></div><div class="shift">SHIFT <span>□ A &nbsp; □ B</span></div></header>
<div class="instruction"><strong>Mark each bag as it is packed.</strong> Hand in consecutive checked ID ranges for reconciliation.</div>
<div class="recipe"><h2>Per bag <span> / six-item recipe</span></h2><ul>{items}</ul></div>
<div class="grid-heading"><h2>Bag IDs</h2><span>CHECK ONE BOX FOR EACH COMPLETED BAG</span></div><div class="grid">{cells}</div>
<footer><div><strong>The Thirteenth Kit</strong> · Independent planning example · Unaffiliated<br>Source SHA-256 · {digest[:12]}</div><div class="url">Reconcile checked ranges<br><strong>https://droptops.github.io/thirteenth-kit/closeout/</strong></div></footer></section>''')
    return '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>The Thirteenth Kit · Packing checkoff</title><style>
*{box-sizing:border-box}body{margin:0;background:#d8d4c8;color:#172c25;font-family:Arial,Helvetica,sans-serif}.page{width:8.5in;height:11in;padding:.42in .48in;background:#faf7ed;margin:24px auto;display:flex;flex-direction:column;overflow:hidden}header{display:flex;justify-content:space-between;align-items:flex-start;border-top:7px solid #173c30;padding-top:12px}.eyebrow{font-size:10px;letter-spacing:.16em;font-weight:800;margin:0;color:#a7352d}.eyebrow span{color:#315548}h1{font-family:Georgia,serif;font-size:34px;line-height:1;margin:9px 0 4px}h1 em{font-weight:normal}.subtitle{font-size:12px;margin:0;color:#40594c}.shift{font-size:9px;font-weight:bold;letter-spacing:.12em;border:1px solid #173c30;padding:9px}.shift span{display:block;font-size:14px;letter-spacing:0;margin-top:4px}.instruction{margin:15px 0 12px;padding:10px 12px;background:#e8eee7;border-left:4px solid #a7352d;font-size:12px;line-height:1.35}.recipe h2,.grid-heading h2{font-family:Georgia,serif;font-size:18px;margin:0}.recipe h2 span{font:10px Arial,sans-serif;text-transform:uppercase;letter-spacing:.12em;color:#a7352d}.recipe ul{list-style:none;padding:0;margin:7px 0 13px;display:grid;grid-template-columns:1fr 1fr;gap:4px 14px}.recipe li{display:flex;align-items:center;font-size:12px;line-height:1.2;border-bottom:1px solid #cad2c8;padding:3px 0}.recipe li b{font-size:15px;width:24px;color:#a7352d}.grid-heading{display:flex;justify-content:space-between;align-items:baseline;border-bottom:2px solid #173c30;padding-bottom:5px}.grid-heading span{font-size:8px;font-weight:bold;letter-spacing:.1em}.grid{display:grid;grid-template-columns:repeat(10,1fr);margin-top:8px;border-top:1px solid #84978a;border-left:1px solid #84978a}.ticket{height:.68in;border-right:1px solid #84978a;border-bottom:1px solid #84978a;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;font-size:12px;font-weight:bold;color:#142c22}.box{width:23px;height:23px;border:1.6px solid #172c25;background:#fff}footer{margin-top:auto;border-top:2px solid #173c30;padding-top:9px;display:flex;justify-content:space-between;gap:10px;font-size:9px;line-height:1.5;color:#344a3e}.url{text-align:right;overflow-wrap:anywhere}@page{size:letter;margin:0}@media print{body{background:white}.page{margin:0;break-after:page;page-break-after:always;-webkit-print-color-adjust:exact;print-color-adjust:exact}.page:last-child{break-after:auto;page-break-after:auto}}@media screen and (max-width:850px){body{overflow-x:auto}.page{margin:0}}
</style></head><body>''' + ''.join(pages) + '</body></html>'


def main() -> None:
    sys.stdout.buffer.write(render(SOURCE.read_bytes()).encode('utf-8'))


if __name__ == '__main__':
    main()
