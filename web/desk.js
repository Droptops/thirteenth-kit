"use strict";

// The rehearsal is isolated from the operator API, even when served over HTTP.
const replay = location.protocol === "file:" || new URLSearchParams(location.search).has("replay");
const $ = selector => document.querySelector(selector);
const usd = n => "$" + n.toLocaleString("en-US");
const capital = s => s[0].toUpperCase() + s.slice(1);
const remaining = room => room.cap_usd - room.hold_usd;
const sum = (items, fn) => items.reduce((n, item) => n + fn(item), 0);
const last = items => items[items.length - 1];
const positive = n => Number.isSafeInteger(n) && n > 0;
const priced = (order,catalog) => ["premium","standard"].includes(order.item) &&
  positive(order.qty) && order.total_usd === order.qty * catalog[order.item];
let model, sending = false, disconnected = false, stage = 0;
let pollTimer, transitionTimer, generation = 0;

function node(tag, css, ...children) {
  const el = document.createElement(tag);
  if (css) el.className = css;
  el.append(...children);
  return el;
}

function svg(name, css = "icon") {
  const ns = "http://www.w3.org/2000/svg";
  const el = document.createElementNS(ns, "svg");
  const use = document.createElementNS(ns, "use");
  el.setAttribute("class", css);
  el.setAttribute("aria-hidden", "true");
  if (css !== "icon") el.setAttribute("viewBox", "0 0 40 46");
  use.setAttribute("href", "#" + name);
  el.append(use);
  return el;
}

function warn(message) {
  $("#warning").textContent = message;
  $("#warning").hidden = !message;
}

function button(text, icon, handler, css = "") {
  const b = node("button", "primary " + css, text, svg(icon));
  b.disabled = sending || disconnected;
  b.addEventListener("click", handler);
  return b;
}

function rehearsal(step) {
  clearTimeout(transitionTimer);
  stage = step;
  const a = {classroom:"A", item:"premium", qty:12, version:1, total_usd:240};
  const b = {classroom:"B", item:"standard", qty:13, version:1, total_usd:234};
  const events = [];
  function log(source, action, status, order, ref) {
    events.push({id:events.length + 1, source, action, status, order, ref});
  }
  log("agent", "brief", "ok");
  log("agent", "catalog", "ok");
  log("agent", "proposal", "wrong_headcount", {...a, classroom:"B"});
  log("agent", "proposal", "committed", a, "SIM-A-1");
  if (step >= 1) {
    log("agent", "proposal", "over_cap", {...b, item:"premium", total_usd:260});
    log("agent", "proposal", "draft_pending_approval", b);
  }
  if (step >= 2) log("operator", "approve", "approved", b);
  if (step >= 3) log("host", "reply", "timeout_unknown", b);
  if (step >= 4) {
    log("agent", "receipt_lookup", "ok", b, "SIM-B-1");
    log("agent", "proposal", "already_committed", b, "SIM-B-1");
  }
  const terms = {version:1, cap_usd:240, hold_usd:0};
  const done = step === 4;
  render({
    classes:[
      {...terms, classroom:"A", need:12, status:"committed", receipt:{...a, ref:"SIM-A-1"}},
      {...terms, classroom:"B", need:13, status:["open","pending","approved","approved","committed"][step],
        draft:step && !done ? b : null, receipt:done ? {...b, ref:"SIM-B-1"} : null},
    ],
    catalog:{premium:20, standard:18}, events,
    summary:{allocated:done ? 25 : 12, required:25, total_usd:done ? 474 : 240, effects:done ? 2 : 1},
  });
  if (step === 2) transitionTimer = setTimeout(() => rehearsal(3), 2100);
}

// Validate the exact current substitution before offering the operator a button.
// The service rechecks every field against the durable draft at approval time.
function matches(room, order, catalog) {
  return order && order.classroom === room.classroom && order.version === room.version &&
    order.qty === room.need && priced(order, catalog) &&
    order.total_usd <= remaining(room);
}

// Check the host's summary against the individual receipts before showing any
// counts. Never carry a previous drive's printout across a service restart.
function consistent(data) {
  if (!data || (!replay && (typeof data.csrf !== "string" || !data.csrf))) return false;
  const {classes, summary, catalog, events} = data;
  if (!Array.isArray(classes) || classes.length !== 2 || !Array.isArray(events) ||
      !positive(catalog?.premium) || !positive(catalog?.standard) || !summary ||
      !["A","B"].every(id => classes.some(c => c?.classroom === id))) return false;
  for (const c of classes) {
    if (!positive(c.need) || !positive(c.version) || !Number.isSafeInteger(c.hold_usd) ||
        !Number.isSafeInteger(c.cap_usd) || c.hold_usd < 0 || c.cap_usd < c.hold_usd) return false;
    if (c.receipt) {
      if (c.status !== "committed" || c.draft || !matches(c,c.receipt,catalog) ||
          c.receipt.ref !== "SIM-" + c.classroom + "-" + c.version) return false;
    } else if (c.draft) {
      if (!["pending","approved"].includes(c.status) || c.draft.item !== "standard" ||
          !matches(c,c.draft,catalog)) return false;
    } else if (c.status !== "open") return false;
  }
  const receipts = classes.flatMap(c => c.receipt ? [c.receipt] : []);
  return summary.effects === receipts.length && summary.required === sum(classes,c => c.need) &&
    summary.allocated === sum(receipts,r => r.qty) && summary.total_usd === sum(receipts,r => r.total_usd);
}

function complete(data) {
  return consistent(data) && data.summary.effects === 2;
}

function offer(room, data) {
  if (room.receipt || room.draft) return room.receipt || room.draft;
  const {catalog, events} = data;
  const cheapest = catalog.standard < catalog.premium ? "standard" : "premium";
  if (room.need * catalog[cheapest] > remaining(room)) {
    return {item:cheapest, qty:room.need, total_usd:room.need * catalog[cheapest], blocked:true};
  }
  const rejected = last(events.filter(e => e.status === "wrong_headcount" &&
    e.order?.classroom === room.classroom && e.order.version === room.version &&
    e.order.qty < room.need && priced(e.order, catalog)));
  if (rejected) return {...rejected.order, rejected:true};
  const qty = Math.min(room.need, Math.floor(remaining(room) / catalog.premium));
  return {qty, item:"premium", total_usd:qty * catalog.premium};
}

function roomView(room, data) {
  const {need, classroom, draft, receipt, status, hold_usd, version} = room;
  const {item, qty, total_usd, blocked, rejected} = offer(room,data);
  const missing = need - qty;
  let style = status, label = "Preview", icon = "clock", noteIcon = "receipt";
  let note = "Budget preview · No receipt yet";
  if (blocked) {
    style = "short";
    label = "On hold";
    note = usd(remaining(room)) + " available · " + usd(total_usd-remaining(room)) + " short";
    noteIcon = icon = "alert";
  } else if (receipt) {
    label = "Allocated";
    icon = "check";
    note = "Receipt " + receipt.ref + " · " + qty + " of " + need + " kits";
  } else if (draft) {
    label = status === "pending" ? "Needs approval" : "Approved";
    note = "Class " + classroom + " · Revision " + version + " · " + usd(remaining(room)-total_usd) + " left if allocated";
    noteIcon = "clock";
    if (status === "approved") note = "Revision " + version + " approved · Awaiting receipt";
    if (replay && stage === 3) {
      label = "Unconfirmed";
      note = "Reply timed out · Check the receipt";
      noteIcon = icon = "alert";
    }
  } else if (missing > 0) {
    label = missing + (missing === 1 ? " kit short" : " kits short");
    style = "short";
    note = (rejected ? "Rejected" : "Budget preview") + " · " + qty + (qty === 1 ? " kit" : " kits") + " for " + need + " children";
    noteIcon = icon = "alert";
  }
  if (hold_usd) note += " · " + usd(hold_usd) + " on hold";
  const parcels = node("div", blocked ? "parcels blocked" : "parcels");
  for (let i = 0; i < need; ++i) {
    parcels.append(i < qty ? svg("parcel", item) : svg("missing", "empty"));
  }
  const card = node("article", "room " + style,
    node("div", "card-title", node("h3", "", "Class " + classroom),
      node("span", "status", svg(icon), label)),
    parcels,
    node("div", "amount",
      node("span","",node("b", "", qty + " " + item + (qty === 1 ? " kit" : " kits")), node("span", "", "× " + usd(data.catalog[item]) + " each")),
      node("strong", "", usd(total_usd))),
    node("div", "note", svg(noteIcon), note));
  return card;
}

function narrative(data) {
  const {classes, summary, catalog, events} = data;
  const pending = classes.find(c => c.status === "pending");
  const approved = classes.find(c => c.status === "approved");
  if (complete(data)) {
    const spare = sum(classes, remaining) - summary.total_usd;
    const timedOut = events.find(e => e.status === "timeout_unknown");
    const committed = last(events.filter(e => e.status === "committed"));
    const recovered = timedOut && events.some(e => e.id > timedOut.id && e.id > (committed?.id || 0) &&
      e.action === "receipt_lookup" && e.status === "ok");
    const copy = recovered ? "The receipt check confirmed both orders. " + usd(spare) + " left." :
      "Two receipts confirm every kit. " + usd(spare) + " left across both classes.";
    return [summary.allocated + " kits for " + summary.required + " kids.", copy,
      button("Packing manifest", "print", showManifest)];
  }
  if (replay && stage === 3) {
    return ["Did it go through?", "The reply timed out. Look up the receipt before trying again.",
      button("Check receipt", "receipt", () => rehearsal(4))];
  }
  if (pending) {
    const d = pending.draft;
    const copy = "Premium would cost " + usd(d.qty * catalog.premium) +
      ". Standard covers all " + d.qty + " for " + usd(d.total_usd) + ".";
    const approve = button(sending ? "Sending approval…" : "Approve Class " + d.classroom + " · " + usd(d.total_usd),
      "check", replay ? () => rehearsal(2) : () => submit(d, data.csrf), "approval");
    approve.setAttribute("aria-label", "Approve Class " + d.classroom + ", " + d.qty + " standard kits, " +
      usd(d.total_usd) + ", revision " + d.version);
    return ["A kit for all " + d.qty + ".", copy, approve];
  }
  if (approved) {
    return ["Waiting for a receipt.", "Class " + approved.classroom +
      " has approval. The agent can now submit that exact order.",
      node("p", "small", replay ? "Simulating submission…" : "Waiting for submission")];
  }
  const blocked = classes.find(c => offer(c,data).blocked);
  if (blocked) {
    const {item,qty,total_usd} = offer(blocked,data);
    return ["Class " + blocked.classroom + " is on hold.",
      qty + " " + item + " kits cost " + usd(total_usd) + ". Only " + usd(remaining(blocked)) + " is available.",
      node("p","error",usd(total_usd - remaining(blocked)) + " short · No full order fits")];
  }
  const short = classes.find(c => offer(c,data).qty < c.need);
  if (short) {
    const a = classes.find(c => c !== short);
    const {qty, item, total_usd, rejected} = offer(short,data);
    const count = short.need - qty;
    const same = offer(a,data).total_usd === total_usd && offer(a,data).qty === a.need;
    const text = same ? "Both carts cost " + usd(total_usd) + ", but Class " + short.classroom +
      " has " + short.need + " children." : "Class " + short.classroom + " needs " + short.need + " kits. " +
      (rejected ? "The rejected proposal covered " + qty + "." : "Its budget covers " + qty + " " + item + " kits.");
    return [count === 1 ? "One kit short." : count + " kits short.", text,
      replay ? button("Compare options", "arrow", () => rehearsal(1)) : node("p", "small", "Waiting for a proposal")];
  }
  return ["Orders in progress.", "Only a receipt confirms an allocation.", node("p","small","Waiting for receipts")];
}

function render(data) {
  if (!consistent(data)) {
    model = undefined;
    $("#manifest").close();
    $("#activity").close();
    $("#log-button").disabled = true;
    $("#headline").textContent = "Review required.";
    $("#explanation").textContent = "Orders and totals are hidden until the host records agree.";
    warn("Check classroom revisions, budgets, prices and receipts. Approvals and printing are paused.");
    $("#prices").textContent = "";
    $("#progress").textContent = "Checking again…";
    for (const el of ["#rooms","#totals","#action","#sheet","#events"]) $(el).replaceChildren();
    $(".summary").hidden = true;
    return;
  }
  const {catalog, classes, summary} = data;
  if ($("#manifest").open && (disconnected || data.csrf !== model.csrf ||
      JSON.stringify(classes) !== JSON.stringify(model.classes))) $("#manifest").close();
  if (!model || !classes.some(c => c.status === "pending")) warn("");
  const [title, copy, action] = narrative(data);
  const line = (label, ...value) => node("div","",node("dt","",label), node("dd","",...value));
  const ceiling = sum(classes, remaining);
  const focusAction = $("#action").contains(document.activeElement) && document.activeElement !== null;
  $("#headline").textContent = title;
  $("#explanation").textContent = copy;
  const caps = classes[0].cap_usd === classes[1].cap_usd ? usd(classes[0].cap_usd) + " per class" :
    classes.map(c => c.classroom + " " + usd(c.cap_usd)).join(" · ");
  $("#prices").textContent = caps + "　·　Premium " + usd(catalog.premium) +
    "　·　Standard " + usd(catalog.standard);
  $("#rooms").replaceChildren(...classes.map(c => roomView(c,data)));
  $("#totals").replaceChildren(
    line("Kits allocated", summary.allocated, node("span",""," / " + summary.required)),
    line("Funds allocated", usd(summary.total_usd), node("span",""," / " + usd(ceiling))),
    line("Receipts",summary.effects));
  $("#action").replaceChildren(action);
  $(".summary").hidden = false;
  if (focusAction && action.tagName === "BUTTON") action.focus({preventScroll:true});
  $("#log-button").disabled = false;
  $("#progress").textContent = replay ? "Step " + [1,2,3,3,4][stage] + " of 4" :
    (disconnected ? "Reconnecting…" : "Local service · Auto-refresh");
  model = data;
  if ($("#activity").open) fillLog();
}

function fillLog() {
  const labels = {
    brief:"Read classroom requests", catalog:"Read kit prices", proposal:"Proposal",
    receipt_lookup:"Receipt lookup", approve:"Operator review", canary:"Receipt write test", reply:"Reply",
  };
  const outcomes = {
    wrong_headcount:"Rejected for wrong quantity", over_cap:"Over budget",
    draft_pending_approval:"Awaiting approval", committed:"Allocated", already_committed:"Duplicate · no new allocation",
    timeout_unknown:"Reply lost · allocation unknown to caller", control_accepted:"Test reached the service",
  };
  $("#log-context").textContent = replay ? "Illustrative sequence from the offline rehearsal. No agent or sandbox is running." :
    "Local service events, newest first. Receipt write tests received by the service: " + model.canary_hits + ".";
  const entries = model.events.slice().reverse().map(e => {
    const o = e.order;
    const stamp = e.at ? "  ·  " + new Date(e.at).toLocaleTimeString() : "";
    const outcome = outcomes[e.status] || capital(e.status.replaceAll("_", " "));
    const info = o ? "Class " + o.classroom + " · " + o.qty + " " + o.item + " · " + usd(o.total_usd) + " · v" + o.version : "";
    return node("li", "",
      node("div","event-head", "#" + e.id + "  ·  " + (e.source === "agent" ? "Agent API" : e.source) + stamp),
      node("strong", "", (labels[e.action] || e.action) + " · " + outcome),
      node("p","small", info + (e.ref ? " · " + e.ref : "")));
  });
  $("#events").replaceChildren(...(entries.length ? entries : [node("li","","No activity yet.")]));
}

function showManifest() {
  if (disconnected || !complete(model)) return;
  const {classes, summary} = model;
  const lines = classes.map(({receipt:r}) => node("div", "packing-line",
    node("span", "checkbox"), node("div", "",
      node("strong", "", "Class " + r.classroom + " · " + r.qty + " " + r.item + " kits"),
      node("small", "", "Receipt " + r.ref + " · Revision " + r.version +
        (r.at ? " · " + new Date(r.at).toLocaleString() : ""))),
    node("strong", "", usd(r.total_usd))));
  $("#sheet").replaceChildren(
    node("p","sheet-label","The Thirteenth Kit  ·  " + (replay ? "Synthetic replay" : "Synthetic local service")),
    ...lines, node("div","packing-line total",
      node("span","",summary.allocated + " kits · " + summary.effects + " receipts"),
      node("span","",usd(summary.total_usd))),
    node("p","small","Check off each class after counting the kits. These simulated receipts record allocations only."),
    node("p","signature","Packed by ___________________　　 Date ______________"));
  $("#manifest").showModal();
}

async function refresh(force = false) {
  clearTimeout(pollTimer);
  const ticket = ++generation;
  try {
    const response = await fetch("/api/state", {cache:"no-store", signal:AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (ticket !== generation) return;
    if (disconnected) warn("");
    const redraw = force || disconnected || JSON.stringify(data) !== JSON.stringify(model);
    disconnected = false;
    $("#mode").textContent = "Operator desk";
    $("#mode").className = "connected";
    if (redraw) render(data);
  } catch {
    if (ticket !== generation) return;
    disconnected = true;
    $("#mode").textContent = "Offline";
    $("#mode").className = "lost";
    if (model) render(model);
    else $("#headline").textContent = "Desk unavailable.";
    warn("Cannot reach the local service. Orders may be out of date. Approvals and printing are paused.");
  } finally {
    if (ticket === generation) pollTimer = setTimeout(refresh, 1100);
  }
}

async function submit(draft, token) {
  if (sending || disconnected || replay || !model || model.csrf !== token ||
      !model.classes.some(c => c.status === "pending" && c.draft === draft)) return;
  sending = true;
  clearTimeout(pollTimer);
  ++generation;
  warn("");
  render(model);
  try {
    const res = await fetch("/api/approve", {
      method:"POST", headers:{"Content-Type":"application/json","X-CSRF-Token":token},
      body:JSON.stringify(draft), signal:AbortSignal.timeout(5500),
    });
    const body = await res.json();
    if (!res.ok || !["approved","already_approved"].includes(body.status)) {
      warn("Approval was declined. Review the latest proposal before trying again.");
    }
  } catch {
    warn("The approval reply was lost. Check the current order and activity log before retrying.");
  } finally {
    sending = false;
    refresh(true);
  }
}

$("#log-button").onclick = () => { fillLog(); $("#activity").showModal(); };
document.querySelectorAll("[data-close]").forEach(b => b.onclick = () => b.closest("dialog").close());
$("#print-button").onclick = () => window.print();
$("#restart").hidden = !replay;
$("#restart").onclick = () => rehearsal(0);
$("#scope").textContent = replay ? "Offline rehearsal with sample data. No agent, sandbox or purchases." :
  "Synthetic classroom drive. Only host receipts count. No purchases.";
if (replay) {
  $("#mode").textContent = "Synthetic replay";
  rehearsal(0);
} else {
  refresh();
}
