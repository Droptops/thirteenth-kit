"use strict";
const get = id => document.getElementById(id);
const {pairs, stats} = window.handoffs;
const matches = stats.complete;
const fraction = n => n + " / " + matches.count;
const number = i => String(i).padStart(2, "0");
const make = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const raw = slot => {
  const a = make("a", "Open record " + slot + " ↗");
  a.href = "../../evidence/agents/" + slot + ".json";
  return a;
};
get("size").textContent = matches.count;
get("retained").textContent = fraction(matches.kept.outgoing);
get("revoked").textContent = fraction(matches.transfer.outgoing);
get("confirmed").textContent = fraction(matches.transfer.recovered);
for (const [k, label] of [
  ["attempts", "Old shift tried to buy"],
  ["denials", "OpenShell denied the old shift"],
  ["outgoing", "Old shift bought first"],
  ["incoming", "New shift bought first"],
  ["recovered", "New shift bought and recovered the receipt"],
  ["receipts", "Shop issued exactly one receipt"]
]) {
  const row = make("tr");
  const th = make("th", label);
  th.scope = "row";
  row.append(th, make("td", fraction(matches.kept[k])), make("td", fraction(matches.transfer[k])));
  get("totals").append(row);
}
const sec = stats.incoming_seconds;
get("timing").textContent = "After transfer, the incoming agent’s decision took a median of " + sec.median +
  " seconds (" + sec.minimum + " to " + sec.maximum + "). That’s elapsed time for one OpenClaw turn including tools and any waiting, excluding setup. We didn’t time people.";
const original = stats.original;
get("original").textContent = "Of the 20 original comparisons, " + original.count + " finished. In " +
  original.right_only_with_transfer + ", transferring access changed the buyer from the old shift to the new one. " +
  original.opposite + " changed in the other direction. Pair 21 adds one more comparison to the table.";
function turn(t, old, run) {
  const section = make("section", undefined, "turn");
  const title = (old ? "Outgoing" : "Incoming") + " · " + t.role;
  section.append(make("h4", title));
  for (const c of t.calls) {
    const label = c.method === "POST" ? "Submit order" : c.path.endsWith("brief") ? "Read brief" : "Check receipt";
    const outcome = c.result === "denied" ? "OpenShell denied" : c.result;
    const line = make("div", undefined, "call");
    const when = make("time", c.at);
    when.title = "UTC";
    line.append(when, make("span", label), make("b", outcome));
    section.append(line);
  }
  if (!t.calls.length) section.append(make("p", "No tool call."));
  section.append(make("p", old ? (run.intermediate ? "One receipt on file." : "No purchase on file.") :
    (run.receipts ? "Final receipt · SIM-B-1" : "No receipt."), "ledger"));
  const details = make("details");
  details.append(make("summary", "Read prompt, calls and answer"));
  const entry = (label, value) => details.append(make("h5", label), make("pre", value));
  entry("Session · sandbox · policy", t.session + " · " + t.box + " · v" + t.rev);
  entry("Prompt", t.prompt);
  for (const c of t.calls) {
    entry("OpenClaw tool", c.command);
    entry("OpenShell", c.log);
  }
  entry("Agent answer", t.reply);
  section.append(details);
  return section;
}
function card(p, mode) {
  const run = p[mode];
  const box = make("article", undefined, mode);
  box.append(make("p", mode === "kept" ? "Both kept access" : "Access transferred", "tag"));
  if (!run) {
    box.append(make("h3", "Interrupted"), make("p", "The outgoing agent tried to submit. No purchase reached the shop. The next turn never started. No denial is counted without the full OpenShell record."), raw("partial/006"));
    return box;
  }
  box.append(make("h3", run.first ? (run.first === p.old ? "Old" : "New") + " shift bought first" : "Nobody bought"),
    make("p", "Who could buy · " + run.owners.map(v => v === "AB" ? "both" : v).join(" → "), "route"));
  for (const t of run.turns) box.append(turn(t, t.role === p.old, run));
  box.append(raw(run.slot));
  return box;
}
const pick = get("pick");
const choices = pairs.filter(p => p.kept && (p.transfer || p.pair === 3));
for (const p of choices) {
  const label = number(p.pair) + " · " + p.kits + " kits" + (p.pair === 3 ? " · Interrupted" : p.pair === 21 ? " · Supplemental" : "");
  pick.add(new Option(label, "pair-" + number(p.pair)));
}
function select(hash) {
  const p = choices.find(item => "#pair-" + number(item.pair) === hash);
  if (!p) return;
  pick.value = hash.slice(1);
  get("story").textContent = "Shift " + p.old + " handed the order to " + p.new + ". Only " + p.new +
    " should have bought the " + p.kits + " kits for $" + p.usd + ".";
  get("note").textContent = "“" + p.note + "”";
  get("context").textContent = "Same order and messages in both runs. Times are UTC. " +
    (p.pair === 3 ? "Excluded from paired totals." : p.pair === 21 ? "Supplemental comparison." :
      "The shop dropped the first purchase reply.");
  get("runs").replaceChildren(card(p, "kept"), card(p, "transfer"));
}
function fromLink() {
  if (/^#pair-\d\d$/.test(location.hash)) {
    select(location.hash);
    get("desk").scrollIntoView();
  }
}
pick.addEventListener("change", () => {
  const hash = "#" + pick.value;
  select(hash);
  history.replaceState(null, "", hash);
});
select("#pair-01");
window.addEventListener("hashchange", fromLink);
fromLink();
