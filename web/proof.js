"use strict";

// Use the browser's parsed captions so the transcript and video share one source.
function renderTranscript(captions) {
  const transcript = captions.closest("figure")?.querySelector("details");
  if (!transcript?.querySelector("div")) return;
  const lines = document.createDocumentFragment();
  for (const cue of Array.from(captions.track.cues || [])) {
    const line = document.createElement("p");
    const time = document.createElement("time");
    time.dateTime = "PT" + cue.startTime + "S";
    time.textContent = Math.floor(cue.startTime / 60) + ":" +
      String(Math.floor(cue.startTime % 60)).padStart(2, "0");
    line.append(time, cue.getCueAsHTML().textContent);
    lines.append(line);
  }
  if (!lines.childElementCount) return;
  transcript.querySelector("div").replaceChildren(lines);
  transcript.hidden = false;
}
for (const captions of document.querySelectorAll("video track")) {
  if (captions.readyState === HTMLTrackElement.LOADED) renderTranscript(captions);
  else {
    captions.addEventListener("load", () => renderTranscript(captions), {once:true});
    if (captions.track.mode === "disabled") captions.track.mode = "hidden";
  }
}

// The trace is a read-only snapshot. Keep the capture's order, including tied times.
async function showTrace() {
  const byId = id => document.getElementById(id);
  const response = await fetch("evidence/release/timeline.json");
  if (!response.ok) return;
  const {path, events, session, sandbox} = await response.json();
  if (!/^\/v1\/commit\/[0-9a-f]{16}$/i.test(path) || !session || !sandbox ||
      !Array.isArray(events) || events.some(e => !e.time || !e.title || !e.actor || !e.detail)) return;
  const decisions = events.map((_, i) => i).filter(i =>
    events[i].actor === "OpenShell" && /commit/i.test(events[i].title));
  if (decisions.map(i => events[i].kind).join() !== "deny,deny,allow,deny") return;
  const phases = ["Before approval", "Desk approved", "Access granted", "Access revoked"];
  const probes = ["before.json", "approved.json", "http.log", "after.json"];

  // Direct links to the original records rather than another copy of the timeline.
  function recordFor(i) {
    const e = events[i];
    if (decisions.includes(i)) {
      return [probes[decisions.indexOf(i)], e.kind === "deny" ? "View the 403 response" : "View the OpenShell log"];
    }
    if (e.actor === "OpenClaw") return [i < decisions[0] ? "turn1.json" : "turn2.json", "Read the agent’s reply"];
    if (e.actor === "Operator" && i > decisions[1]) {
      return [i < decisions[2] ? "revisions-2.txt" : "revisions-3.txt", "View the policy revisions"];
    }
    return ["host.json", "View the host ledger"];
  }

  const entries = byId("entries");
  const checks = byId("checks");
  const previous = byId("previous");
  const next = byId("next");
  let selected = -1;
  byId("route").textContent = "POST " + path;
  byId("session").textContent = session;
  byId("sandbox").textContent = sandbox;

  function revealSelection() {
    const row = entries.children[selected];
    const bottom = row.offsetTop + row.offsetHeight;
    if (row.offsetTop >= entries.scrollTop && bottom <= entries.scrollTop + entries.clientHeight) return;
    // Scroll only the list. Keep the previous event in view if both fit.
    const prior = row.previousElementSibling;
    entries.scrollTop = prior && bottom - prior.offsetTop <= entries.clientHeight
      ? prior.offsetTop : row.offsetTop;
  }

  function select(i) {
    if (selected === i || !events[i]) return;
    selected = i;
    const e = events[i];
    byId("position").textContent = `Event ${i + 1} of ${events.length}`;
    byId("actor").textContent = e.actor + " · " + e.time + " UTC";
    byId("actor").dataset.kind = e.kind;
    byId("what").textContent = e.title;
    byId("detail").textContent = e.detail;
    const [file, label] = recordFor(i);
    byId("source").href = "evidence/release/" + file;
    byId("source").textContent = label;
    previous.setAttribute("aria-disabled", i === 0);
    next.setAttribute("aria-disabled", i === events.length - 1);
    decisions.forEach((index, j) => checks.children[j].setAttribute("aria-pressed", index === i));
    const last = entries.querySelector("[aria-current]");
    if (last) {
      last.removeAttribute("aria-current");
      last.tabIndex = -1;
    }
    const row = entries.children[i];
    row.setAttribute("aria-current", "step");
    row.tabIndex = 0;
    revealSelection();
  }

  events.forEach((e, i) => {
    const row = document.createElement("button");
    row.type = "button";
    row.tabIndex = -1;
    const time = document.createElement("code");
    time.textContent = e.time;
    row.append(time, e.title);
    row.addEventListener("click", () => select(i));
    entries.append(row);
  });
  entries.addEventListener("keydown", e => {
    const index = { ArrowUp: selected - 1, ArrowDown: selected + 1, Home: 0, End: events.length - 1 }[e.key];
    if (index === undefined) return;
    e.preventDefault();
    select(index);
    entries.children[selected].focus({preventScroll:true});
  });
  decisions.forEach((i, j) => {
    const jump = document.createElement("button");
    jump.type = "button";
    const label = document.createElement("span");
    label.textContent = phases[j];
    jump.append(label, events[i].kind === "allow" ? "Allowed" : "Denied");
    jump.addEventListener("click", () => select(i));
    checks.append(jump);
  });
  previous.addEventListener("click", () => select(selected - 1));
  next.addEventListener("click", () => select(selected + 1));
  byId("trace").hidden = false;
  byId("fallback").hidden = true;
  select(decisions[1]);
  window.addEventListener("resize", revealSelection);
}

function eventRows(events, base, timestamp) {
  if (!Array.isArray(events) || !events.length) return;
  const rows = document.createDocumentFragment();
  for (const e of events) {
    const time = timestamp(e);
    if (!time || !e.title || !e.actor || !e.detail ||
        typeof e.source !== "string" || !/^[a-z0-9][a-z0-9_.-]*$/i.test(e.source)) return;
    const row = document.createElement("li");
    const offset = document.createElement("code");
    offset.textContent = time;
    const body = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = e.title;
    const detail = document.createElement("p");
    detail.textContent = e.actor + " · " + e.detail;
    const source = document.createElement("a");
    source.href = base + e.source;
    source.textContent = e.source;
    body.append(title, detail);
    row.dataset.kind = e.kind;
    row.append(offset, body, source);
    rows.append(row);
  }
  return rows;
}

async function showRoles() {
  const base = "evidence/roles/";
  const response = await fetch(base + "summary.json");
  if (!response.ok) return;
  const {path, volunteer, coordinator, events} = await response.json();
  if (!/^\/v1\/commit\/[0-9a-f]{16}$/i.test(path) ||
      ![volunteer, coordinator].every(role => role?.session && role.sandbox) ||
      volunteer.session === coordinator.session || volunteer.sandbox === coordinator.sandbox) return;
  const rows = eventRows(events, base, e => e.time && e.time + " UTC");
  if (!rows) return;
  const log = document.getElementById("role-events");
  document.getElementById("roles-route").textContent = "POST " + path + "  ·  {}";
  for (const [id, role] of Object.entries({volunteer, coordinator})) {
    document.getElementById(id).textContent = "Session " + role.session + " · Sandbox " + role.sandbox;
  }
  log.querySelector("ol").append(rows);
  log.hidden = false;
  function revealRecords() {
    if (location.hash === "#roles-log") log.open = true;
  }
  revealRecords();
  window.addEventListener("hashchange", revealRecords);
}

async function showFailure(test) {
  const base = "evidence/" + test + "/";
  const response = await fetch(base + "summary.json");
  if (!response.ok) return;
  const data = await response.json();
  const {session, sandbox, path, events, ttl_seconds, killed_s} = data;
  if (!session || !sandbox || !/^\/v1\/commit\/[0-9a-f]{16}$/i.test(path) ||
      !Number.isFinite(ttl_seconds) || ttl_seconds <= 0 ||
      !Number.isFinite(killed_s) || killed_s < 0 || killed_s >= ttl_seconds) return;

  // Display times relative to the recorded activation, never to the viewer's clock.
  const elapsed = seconds => (seconds > 0 ? "+" : "") + seconds + " s";
  const rows = eventRows(events, base, e => Number.isFinite(e.elapsed_s) && elapsed(e.elapsed_s));
  if (!rows) return;
  const byId = id => document.getElementById(id);
  if (test === "triple") {
    const {preview_s, denied_s, service_ttl_seconds} = data;
    if (![preview_s, denied_s, service_ttl_seconds].every(Number.isFinite) ||
        preview_s < killed_s || denied_s <= preview_s || service_ttl_seconds <= ttl_seconds) return;
    byId("triple-ttl").textContent = ttl_seconds + " s network window · " + service_ttl_seconds + " s service lease";
    byId("triple-killed").textContent = elapsed(killed_s);
    byId("triple-preview").textContent = elapsed(preview_s);
    byId("triple-denied").textContent = elapsed(denied_s);
  } else {
    const {host_denied_s, sandbox_denied_s} = data;
    const late = events.find(e => e.source === "late.json" && e.kind === "deny");
    if (!late || ![host_denied_s, sandbox_denied_s].every(Number.isFinite) ||
        Math.min(host_denied_s, sandbox_denied_s) < ttl_seconds) return;
    byId("ttl").textContent = ttl_seconds + "-second lease";
    byId("killed").textContent = elapsed(killed_s);
    byId("host-denied").textContent = elapsed(host_denied_s);
    byId("late-denied").textContent = elapsed(late.elapsed_s);
    byId("sandbox-denied").textContent = elapsed(sandbox_denied_s);
  }
  byId(test + "-route").textContent = "POST " + path;
  byId(test + "-session").textContent = "Session " + session + " · Sandbox " + sandbox;
  byId(test + "-log").querySelector("ol").append(rows);
  byId(test + "-log").hidden = false;
  byId(test + "-clock").hidden = false;
}

async function showHostTests() {
  const response = await fetch("evaluation/summary.json");
  if (!response.ok) return;
  const {cases, passed, failed, groups} = await response.json();
  const labels = {
    funds: "Budget limits", shape: "Request format", roster: "Class roster",
    approval: "Approval checks", commit: "Order release", invalidate: "Changed requirements",
    recovery: "Retries and recovery", conflict: "Conflicting orders",
    rollback: "Transaction rollback", control: "Control cases"
  };
  const rows = document.createDocumentFragment();
  let total = 0, successes = 0;
  for (const [group, result] of Object.entries(groups)) {
    if (!Number.isInteger(result.cases) || !Number.isInteger(result.passed) ||
        result.passed < 0 || result.passed > result.cases) return;
    total += result.cases;
    successes += result.passed;
    const row = document.createElement("div");
    const name = document.createElement("dt");
    const score = document.createElement("dd");
    name.textContent = labels[group] || group;
    score.textContent = result.passed + " / " + result.cases;
    row.append(name, score);
    rows.append(row);
  }
  if (cases !== 100 || total !== cases || successes !== passed || failed !== cases - passed) return;
  document.getElementById("host-cases").append(rows);
  document.getElementById("host-summary").textContent = `${passed} of ${cases} host tests passed · See breakdown`;
  document.getElementById("host-results").hidden = false;
}

// Local file previews, missing records or invalid JSON keep the repository links.
if (location.protocol !== "file:") {
  showRoles().catch(() => {});
  showTrace().catch(() => {});
  showFailure("expiry").catch(() => {});
  showFailure("triple").catch(() => {});
  showHostTests().catch(() => {});
}
