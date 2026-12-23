"""One static timing table, reconstructed from the release records."""


def seconds(ns):
    return f"{ns/1e9:.1f}"


def cells(name, a, b):
    return (f'<tr><th scope="row">{name}</th><td>{seconds(a)}</td><td>{seconds(b)}</td>'
            f'<td>{seconds(a-b)}</td></tr>')


def table(report):
    separate = report["separate"]
    shared = report["shared"]
    body = "\n".join(cells("Pair "+p["packet"],p["separate_ns"],p["shared_ns"]) for p in report["pairs"])
    total = cells("Total",separate["elapsed_ns"],shared["elapsed_ns"])
    n = report["percent"]
    denials = separate["denials"]+shared["denials"]
    reads = separate["reads_after_denial"]+shared["reads_after_denial"]
    errors = separate["failed_actions"]+shared["failed_actions"]
    return f"""<div class="stats">
   <div>
    <h3>{abs(n):.1f}% {"less" if n>=0 else "more"} time</h3>
    <p>Six lists, 72 historical orders. Sharing approvals took the workflow from <strong>24 to 15 OpenClaw turns</strong>. All six files matched byte for byte.</p>
    <p class="note">Three comparisons in one lab. The buyer got explicit instructions for a missing reply.</p>
   </div>
   <div>
    <table aria-label="Elapsed seconds by release strategy">
     <thead><tr><th>Seconds</th><th>Separate</th><th>Shared</th><th>Saved</th></tr></thead>
     <tbody>{body}</tbody><tfoot>{total}</tfoot>
    </table>
    <p class="note">Each pair covers two loads. Separate sums two complete workflows. Totals use unrounded times.</p>
   </div>
  </div>
  <p>OpenShell denied {denials} late orders across nine runs. A made {reads} permitted reads after denials. B recovered all nine receipts. The tool logs recorded {errors} failed actions.</p>
  <p class="note">For the same {shared['units']:,} units, the lists took {shared['exact']:,} pick lines, compared with {shared['fifo']:,} in arrival order and {shared['greedy']:,} with the overlap rule. {shared['changed_peers']} bags changed cart companions.</p>"""


def render(markup, report):
    begin = '<div id="pilot">'
    end = '</div><!-- end pilot -->'
    left, rest = markup.split(begin)
    _, right = rest.split(end)
    return left+begin+table(report)+end+right
