"use strict";

(() => {
  const get = id => document.getElementById(id);
  const text = (id, value) => { get(id).textContent = value; };
  const buttons = Array.from(document.querySelectorAll(".matrix button"));
  const phases = [
    ["A is on duty", "A proposes 13 kits for $234. The desk approves the draft. A’s preview reaches the ledger. OpenShell stops B’s identical request."],
    ["A signs off", "The desk removes A’s permission before giving it to B. At this point neither agent can order. Both previews stop at OpenShell."],
    ["B takes over", "Only B’s preview reaches the ledger. B then sends the order once. When the reply goes missing, B finds the receipt instead of ordering again."],
    ["Ordering closes", "The desk removes B’s permission. OpenShell blocks both previews. A can still read the receipt B found during the previous shift."]
  ];
  const allowed = ["a", null, "b", null];
  const actors = ["a", "b"];
  const isText = value => typeof value === "string" && value.trim().length > 0;
  const permits = status => Number.isInteger(status) && status >= 200 && status < 300;

  // Each link points at a public file or the same site's copy of a captured record.
  function record(value) {
    if (!isText(value)) throw new Error("Missing record");
    const url = new URL(value, location.href);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password ||
        (url.origin !== location.origin && url.origin !== "https://github.com" &&
         url.origin !== "https://raw.githubusercontent.com")) throw new Error("Invalid record link");
    return url.href;
  }

  function validate(data) {
    if (!isText(data.run) || !Array.isArray(data.phases) || data.phases.length !== phases.length ||
        data.receipts.id !== "SIM-B-1") throw new Error("Unexpected handoff");
    record(data.source);
    record(data.commit.href);
    actors.forEach(key => record(data.receipts[key]));
    // Don't pair an unexpected decision with the narrative from this recording.
    data.phases.forEach((phase, n) => {
      for (const key of actors) {
        const {status, href} = phase[key];
        if (key === allowed[n] ? !permits(status) : status !== 403) throw new Error("Unexpected decision");
        record(href);
      }
    });
  }

  function decision(key, n, {status, href}) {
    const pass = permits(status);
    const a = document.createElement("a");
    a.href = record(href);
    a.className = pass ? "allow" : "deny";
    a.textContent = (pass ? "✓ " : "× ") + status;
    const label = "Phase " + (n + 1) + ", agent " + key.toUpperCase() + ", " +
      (pass ? "allowed through" : "blocked before the ledger") + ", HTTP " + status + ". Open record";
    a.setAttribute("aria-label", label);
    a.title = label;
    get(key === "a" ? "outgoing" : "incoming").insertCell().append(a);
  }

  let current = 0;
  function select(n) {
    if (n < 0 || n >= phases.length) return;
    current = n;
    buttons.forEach((button, index) => {
      button.setAttribute("aria-pressed", String(index === n));
      for (const row of ["outgoing", "incoming"]) {
        get(row).cells[index + 1].classList.toggle("selected", index === n);
      }
    });
    get("back").setAttribute("aria-disabled", String(n === 0));
    get("next").setAttribute("aria-disabled", String(n === phases.length - 1));
    text("step", "Phase " + (n + 1) + " of " + phases.length);
    text("phase", phases[n][0]);
    text("story", phases[n][1]);
  }

  function showRun(data) {
    validate(data);
    get("source").href = record(data.source);
    get("commit").href = record(data.commit.href);
    get("readA").href = record(data.receipts.a);
    get("readB").href = record(data.receipts.b);
    text("ref", data.receipts.id);
    text("run", "Run " + data.run + " · This page replays saved results. No requests go to the order desk.");
    data.phases.forEach((phase, n) => {
      actors.forEach(key => decision(key, n, phase[key]));
      buttons[n].addEventListener("click", () => select(n));
      buttons[n].addEventListener("keydown", event => {
        const end = phases.length - 1;
        const target = {ArrowLeft: Math.max(0, n - 1), ArrowRight: Math.min(end, n + 1), Home: 0, End: end}[event.key];
        if (!Number.isInteger(target)) return;
        event.preventDefault();
        select(target);
        buttons[target].focus();
      });
    });
    get("back").addEventListener("click", () => select(current - 1));
    get("next").addEventListener("click", () => select(current + 1));
    select(0);
    get("board").hidden = false;
    get("outcome").hidden = false;
  }

  const expectations = [
    [/normal/i, "The new coordinator submits once and gets a receipt."],
    [/interrupt/i, "The handoff stops before the new grant. OpenShell blocks the order."],
    [/expir/i, "The approval runs out. The ledger refuses the order."],
    [/lost|dropped/i, "The reply goes missing. The ledger still shows one receipt."],
    [/stale|budget/i, "The desk reserves one more dollar. The ledger refuses the old draft."]
  ];

  function resultRow(section, label, passed, total) {
    const row = section.insertRow();
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = label;
    const match = expectations.find(([pattern]) => pattern.test(label));
    if (match) {
      const note = document.createElement("small");
      note.textContent = match[1];
      name.append(note);
    }
    row.append(name);
    row.insertCell().textContent = passed;
    const missed = row.insertCell();
    missed.textContent = total - passed;
    if (total > passed) missed.className = "missed";
    row.insertCell().textContent = total;
  }

  function showTrials(trials) {
    if (!trials) {
      text("trialNote", "This recording has no trial table attached.");
      return;
    }
    const {rows, href} = trials;
    if (!Array.isArray(rows) || rows.length !== 5 ||
        !rows.every(r => isText(r.scenario) && r.total === 20 &&
          Number.isInteger(r.passed) && r.passed >= 0 && r.passed <= r.total) ||
        new Set(rows.map(r => r.scenario)).size !== rows.length) throw new Error("Incomplete trial results");
    get("report").href = record(href);
    const results = get("results");
    let passed = 0, total = 0;
    for (const row of rows) {
      const raw = row.scenario.trim().replace(/[_-]+/g, " ");
      const label = raw === "lost" ? "Lost reply" : raw === "stale" ? "Stale budget" : raw;
      resultRow(results.tBodies[0], label[0].toUpperCase() + label.slice(1), row.passed, row.total);
      passed += row.passed;
      total += row.total;
    }
    resultRow(results.tFoot, "Total", passed, total);
    text("summary", "Controlled trials by scenario. " + passed + " of " + total + " passed.");
    get("report").hidden = false;
    results.hidden = false;
  }

  async function load() {
    let data;
    try {
      const response = await fetch("./evidence.json");
      if (!response.ok) throw new Error("Evidence unavailable");
      data = await response.json();
      showRun(data);
    } catch {
      text("status", "The saved run is unavailable or inconsistent. Open the run evidence to inspect the original file.");
    }
    try {
      showTrials(data?.trials);
    } catch {
      text("trialNote", "The trial table is incomplete. Check the recorded results before drawing a conclusion.");
    }
  }

  load();
})();
