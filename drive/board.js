"use strict";

(() => {
  const byId = id => document.getElementById(id);
  const put = (id, value) => { byId(id).textContent = value; };
  const live = new URLSearchParams(location.search).has("live");
  const source = live ? "board.json" : "../evidence/dollar/board.json";
  const stages = ["roster", "draft", "approval", "hold", "stale", "short", "restore", "still_stale",
    "redraft", "approved", "denied", "committed", "recovered", "packed", "verified"];
  const decisions = ["neutral", "neutral", "allow", "warn", "deny", "warn", "neutral", "deny",
    "neutral", "allow", "deny", "allow", "success", "success", "success"];
  const actors = ["Desk", "Coordinator", "Desk", "Desk", "Ledger", "Coordinator", "Desk", "Ledger",
    "Coordinator", "Desk", "OpenShell", "OpenShell", "Coordinator", "Volunteer", "Ledger"];
  const money = value => "$" + value.toLocaleString("en-US");
  const two = value => String(value).padStart(2, "0");
  const safeInt = n => Number.isSafeInteger(n) && n >= 0;
  let snapshots = [], current = 0, timer = null;

  // Protect the display against incomplete or mixed feeds. drive/check.py checks
  // these milestones against the actual service, session and policy evidence.
  function validate(events) {
    if (!Array.isArray(events) || events.length > stages.length ||
        events.length < snapshots.length || (!live && events.length !== stages.length)) return false;
    const base = events[0];
    const fixed = ["session", "volunteer", "target", "students", "roomCount", "cap", "total", "qty"];
    return events.every((row, i) => {
      if (!row || row.n !== i + 1 || row.step !== stages[i] ||
          row.decision !== decisions[i] || row.actor !== actors[i] ||
          typeof row.at !== "string" || !Number.isFinite(Date.parse(row.at)) ||
          !Number.isFinite(row.sec) || row.sec < 0 || (i && row.sec < events[i - 1].sec) ||
          Math.abs(Date.parse(row.at) - Date.parse(base.at) - row.sec * 1000) > 1 ||
          ![row.cap, row.hold, row.qty, row.total, row.students, row.version, row.roomCount].every(safeInt) ||
          !row.qty || row.students !== row.qty || row.hold > row.cap ||
          row.qty > 500 || !row.roomCount || row.roomCount > 200 || row.cap > 1000000 ||
          !/^[A-Z]{1,3}[0-9]{0,3}$/.test(row.target) || row.session === row.volunteer ||
          ![row.target, row.title, row.detail, row.actor, row.session, row.volunteer, row.proof]
            .every(v => typeof v === "string" && v.length) ||
          (i === 0 ? row.path !== null : typeof row.path !== "string" || !/^\/v1\/commit\/[0-9a-f]{16}$/.test(row.path)) ||
          (i < stages.indexOf("committed") ? row.receipt !== null
            : row.receipt !== "SIM-" + row.target + "-" + row.version)) return false;
      const available = base.cap - base.hold;
      const version = row.n <= 3 ? 1 : row.n <= 6 ? 2 : 3;
      if (fixed.some(k => row[k] !== base[k]) ||
          available < 18 * row.qty || row.total !== (available >= 20 * row.qty ? 20 : 18) * row.qty ||
          row.version !== version || row.hold !== (version === 2 ? row.cap - 18 * row.qty + 1 : base.hold) ||
          (row.n >= 2 && row.n <= 8 && row.path !== events[1].path) ||
          (row.n >= 9 && (row.path === events[1].path || row.path !== events[8].path))) return false;
      return i >= snapshots.length || Object.keys(snapshots[i]).every(k => snapshots[i][k] === row[k]);
    });
  }

  function badge(id, text, color = "") {
    byId(id).className = "badge " + color;
    put(id, text);
  }

  function roles(row) {
    const {step, receipt, path} = row;
    put("volunteer", row.volunteer);
    put("coordinator", row.session);
    put("path", path ? "Draft · " + path.slice(-8) : "No draft");
    const tested = current >= stages.indexOf("denied");
    if (tested) badge("volunteerStatus", "OpenShell 403 · Denied", "deny");
    else badge("volunteerStatus", "Read only");
    if (receipt) badge("coordinatorStatus", "OpenShell · Allowed", "allow");
    else if (["stale","short","restore","still_stale"].includes(step)) {
      badge("coordinatorStatus", "Ledger 409 · Stale", "deny");
    } else if (step === "hold") badge("coordinatorStatus", "Hold changed", "warn");
    else if (["approval","approved","denied"].includes(step)) badge("coordinatorStatus", "Desk approved", "warn");
    else badge("coordinatorStatus", path ? "Draft only" : "Waiting");
    put("ref", receipt || "None");
    badge("count", receipt ? row.qty + " kits · " + money(row.total) : "0 kits · $0", receipt ? "allow" : "");
  }

  function history() {
    const nodes = snapshots.slice(Math.max(0, current - 1), current + 1).reverse().map(row => {
      const node = document.createElement("li");
      node.className = row.decision;
      const time = document.createElement("time");
      time.dateTime = row.at;
      time.textContent = new Date(row.at).toISOString().slice(11,23);
      const actor = document.createElement("span");
      actor.className = "actor";
      actor.textContent = row.actor;
      const action = document.createElement("span");
      action.className = "action";
      action.textContent = row.title;
      node.append(time, actor, action);
      return node;
    });
    byId("events").replaceChildren(...nodes);
  }

  function packing(row) {
    const paid = Boolean(row.receipt);
    put("packingMeta", "Recorded event " + row.n + " · " + row.at + " · " + row.session);
    put("packingRoom", "Room " + row.target + " · " + row.students + " students");
    put("packingTotal", paid ? "Pack " + row.qty + (row.total / row.qty === 18 ? " standard" : " premium")
      + " kits · " + money(row.total) : "Hold all kits · $0 confirmed");
    put("packingReceipt", paid ? "Receipt " + row.receipt : "No receipt yet. Leave this room off the packing list.");
    put("packingNote", "At this step · " + row.title);
    byId("packing").className = "ready";
  }

  function show(index) {
    current = index;
    const row = snapshots[index], last = index === stages.length - 1;
    const available = row.cap - row.hold;
    const cost = available < row.qty * 18 ? row.qty * 18 : row.total;
    const short = cost - available;
    put("mode", live ? (last ? "Run complete" : "Live run") : "Recorded replay");
    document.body.classList.toggle("live", live && !last);
    put("time", "+" + row.sec.toFixed(1) + " s");
    put("actor", row.actor);
    put("number", "Event " + two(row.n) + " / " + stages.length);
    put("title", row.title);
    byId("title").classList.toggle("long", row.title.length > 35);
    put("detail", row.detail);
    put("proof", row.proof);
    put("room", "Room " + row.target);
    put("roster", row.roomCount + (row.roomCount === 1 ? " room" : " rooms") + " in CSV · v" + row.version);
    put("cap", money(row.cap));
    put("hold", money(row.hold));
    put("left", money(available));
    document.querySelector(".sheet").classList.toggle("short", short > 0);
    document.querySelector(".equation").classList.toggle("compact", row.cap >= 1000);
    put("required", row.qty + " kits × " + money(cost / row.qty) + " = " + money(cost));
    put("gap", short > 0 ? money(short) + " short" : short === 0 ? "Exact fit" : money(-short) + " left");
    roles(row);
    history();
    packing(row);
    byId("board").hidden = false;
    if (!live) {
      byId("back").disabled = index === 0;
      byId("next").disabled = last;
      byId("restart").disabled = index === 0 && !timer;
      byId("seek").value = row.n;
      put("step", two(row.n) + " / " + stages.length);
      if (last) pause();
    }
  }

  function pause() {
    clearTimeout(timer);
    timer = null;
    put("play", "Play");
  }

  function play() {
    const next = snapshots[current + 1];
    if (!next) return pause();
    const ms = Math.max(3000, Math.min(5000, 1000 * (next.sec - snapshots[current].sec)));
    timer = setTimeout(() => { show(current + 1); play(); }, ms);
    put("play", "Pause");
    byId("restart").disabled = false;
  }

  function jump(index) {
    pause();
    show(index);
  }

  function setupReplay() {
    byId("replay").hidden = byId("links").hidden = false;
    byId("play").onclick = () => {
      if (timer) return pause();
      if (current === stages.length - 1) show(0);
      play();
    };
    byId("restart").onclick = () => jump(0);
    byId("back").onclick = () => jump(current - 1);
    byId("next").onclick = () => jump(current + 1);
    byId("seek").max = String(stages.length);
    byId("seek").oninput = event => jump(Number(event.target.value) - 1);
    byId("print").onclick = () => { pause(); window.print(); };
    window.addEventListener("beforeprint", pause);
    show(0);
  }

  async function poll() {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 3500);
    try {
      const res = await fetch(source, {cache:"no-store", signal:controller.signal});
      if (!res.ok) throw new Error("Unavailable");
      const records = await res.json();
      if (!validate(records)) throw new Error("Invalid events");
      const changed = records.length !== snapshots.length || !byId("failure").hidden;
      snapshots = records;
      byId("failure").hidden = true;
      if (!live) setupReplay();
      else if (!records.length) put("mode", "Waiting for roster");
      else if (changed) show(records.length - 1);
    } catch {
      put("mode", live ? "Waiting for feed" : "Unavailable");
      byId("packing").className = "";
      document.body.classList.remove("live");
      put("failure", live
        ? "The live feed is unavailable. Waiting for a valid update."
        : "Could not load the recorded events. Open this page through a web server and refresh.");
      byId("failure").hidden = false;
    } finally {
      clearTimeout(timeout);
      if (live && snapshots.length < stages.length) setTimeout(poll, 300);
    }
  }
  poll();
})();
