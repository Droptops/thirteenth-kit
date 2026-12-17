"use strict";

(() => {
  function shuffle(values, random) {
    const copy = values.slice();
    for (let i = copy.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1));
      [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    return copy;
  }

  // Each pair has corresponding rooms within one student of each other.
  // The key follows from how we set the budgets, independent of the planner.
  function pair(random = Math.random, previousFirst = null) {
    const first = previousFirst === null ? (random() < 0.5 ? "manual" : "planner")
      : previousFirst === "planner" ? "manual" : "planner";
    const modes = [first, first === "manual" ? "planner" : "manual"];
    const profiles = shuffle([
      {rate: 20, extra: 0},  // exact premium fit
      {rate: 18, extra: 0},  // exact standard fit
      {rate: 18, extra: 5},  // only standard fits, some change
      {rate: 18, extra: -1}, // one dollar short
    ], random);
    const plans = [[], []];
    const sizes = shuffle([0, 0, 1, 1], random);
    const holds = shuffle([0, 9, 12, 15], random);
    profiles.forEach(({rate, extra}, i) => {
      const base = 11 + i * 4 + Math.floor(random() * 3);
      const held = holds[i] && holds[i] + Math.floor(random() * 5);
      plans.forEach((rooms, side) => {
        const students = base + (side === sizes[i] ? 1 : 0);
        const cost = rate * students;
        const item = extra < 0 ? "stop" : rate === 20 ? "premium" : "standard";
        rooms.push({
          input: {students, cap: cost + extra + held, hold: held},
          key: {item, total: extra < 0 ? 0 : cost},
        });
      });
    });
    return shuffle(plans, random).map((rooms, i) => ({
      mode: modes[i],
      rooms: shuffle(rooms, random).map(({input, key}, j) => ({
        input: {room: (i ? "B" : "A") + (j + 1), ...input}, key,
      })),
    }));
  }

  function score(round, answers, elapsedMs) {
    if (!Number.isSafeInteger(elapsedMs) || elapsedMs < 0 || answers.length !== round.rooms.length) {
      throw new Error("Expected a complete timed round.");
    }
    const rows = round.rooms.map(({input, key}, index) => {
      const answer = answers[index];
      if (!answer || !Number.isSafeInteger(answer.total) || answer.total < 0 ||
          !["premium", "standard", "stop"].includes(answer.item)) {
        throw new Error("Complete each room before finishing the round.");
      }
      return {
        input, key, answer,
        missed: answer.item !== key.item || answer.total !== key.total,
      };
    });
    return {mode: round.mode, rows, elapsedMs, mistakes: rows.filter(r => r.missed).length};
  }

  function comparison(results) {
    const manual = results.find(r => r.mode === "manual");
    const planner = results.find(r => r.mode === "planner");
    return {savedMs: manual.elapsedMs - planner.elapsedMs, manual, planner};
  }

  if (typeof module === "object" && module.exports) {
    module.exports = {pair, score, comparison};
    return;
  }

  const get = id => document.getElementById(id);
  const methods = {manual: "By hand", planner: "With the planner"};
  const options = {premium: "Premium", standard: "Standard", stop: "Stop"};
  const directions = {
    manual: "Choose a decision and enter the order total for each room. Check each row as you go.",
    planner: "Review the planner’s suggestions. Correct any errors and check each row as you go.",
  };
  const seconds = ms => (ms / 1000).toFixed(3) + " s";
  const decision = answer => options[answer.item] + " · $" + answer.total;
  const text = (tag, value, className) => {
    const el = document.createElement(tag);
    el.textContent = value;
    if (className) el.className = className;
    return el;
  };

  if (!window.KitPlanner || typeof window.KitPlanner.plan !== "function") {
    get("problem").hidden = false;
    return;
  }

  let rounds = pair(), completed = [], fields, started, timer, leftTab = false;
  function show(state, focus) {
    get("welcome").hidden = state !== "ready" || completed.length > 0;
    for (const section of ["ready", "exercise", "results"]) get(section).hidden = section !== state;
    get("rules").hidden = state === "results";
    get("launch").hidden = state !== "ready";
    if (focus) {
      get(focus).focus({preventScroll: true});
      window.scrollTo(0, 0);
    }
  }

  function prepare(focus) {
    const mode = rounds[completed.length].mode;
    get("step").textContent = completed.length ? "Round 1 saved · Ready for 2 of 2" : "Round 1 of 2";
    get("next").textContent = methods[mode];
    get("directions").textContent = directions[mode];
    get("start").textContent = "Start round " + (completed.length + 1);
    show("ready", focus);
  }

  function progress() {
    const count = fields.filter(f => f.check.checked).length;
    get("progress").textContent = count + " of " + fields.length + " rooms checked";
  }

  function entry({room, students, cap, hold}, proposed) {
    const row = document.createElement("div");
    row.className = "row";
    row.setAttribute("role", "group");
    row.setAttribute("aria-label", "Room " + room + ", " + students + " students, $" + cap + " cap, $" + hold + " hold");
    for (const [title, value] of [["Room", room], ["Students", students], ["Cap", "$" + cap], ["Hold", "$" + hold]]) {
      const cell = text("div", "", "metric");
      cell.append(text("span", title, "mini"), text("span", value));
      row.append(cell);
    }
    const select = document.createElement("select");
    select.add(new Option("Choose", ""));
    for (const [value, label] of Object.entries(options)) select.add(new Option(label, value));
    const total = document.createElement("input");
    total.type = "text";
    total.inputMode = "numeric";
    total.pattern = "[0-9]{1,5}";
    total.title = "Enter 1 to 5 digits in whole dollars.";
    if (proposed) {
      select.value = proposed.item === null ? "stop" : proposed.item;
      total.value = String(proposed.total);
    }
    const check = document.createElement("input");
    check.type = "checkbox";
    check.addEventListener("change", progress);
    for (const [title, control] of [["Decision", select], ["Order total ($)", total], ["Checked", check]]) {
      const label = document.createElement("label");
      control.setAttribute("aria-label", title + " for " + room);
      control.required = true;
      label.append(text("span", title, "mini"), control);
      row.append(label);
    }
    for (const control of [select, total]) {
      control.addEventListener("input", () => {
        check.checked = false;
        progress();
      });
    }
    get("roster").append(row);
    return {select, total, check};
  }

  function tick() {
    get("clock").textContent = ((performance.now() - started) / 1000).toFixed(1) + " s";
  }

  function unfinished(event) {
    event.preventDefault();
    event.returnValue = true;
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden && !get("exercise").hidden) leftTab = true;
  });
  get("start").addEventListener("click", () => {
    if (get("launch").hidden) return;
    started = performance.now();
    const {mode, rooms} = rounds[completed.length];
    const number = completed.length + 1;
    get("method").textContent = methods[mode];
    get("round").textContent = "Round " + number + " of 2";
    get("instruction").textContent = directions[mode];
    get("finish").textContent = "Finish round " + number;
    const draft = mode === "planner" ? window.KitPlanner.plan(rooms.map(r => ({...r.input}))) : [];
    fields = rooms.map((r, i) => entry(r.input, draft[i]));
    progress();
    tick();
    timer = setInterval(tick, 100);
    window.addEventListener("beforeunload", unfinished);
    show("exercise", "method");
  });

  get("exercise").addEventListener("submit", event => {
    event.preventDefault();
    if (get("exercise").hidden || !event.currentTarget.reportValidity()) return;
    const elapsed = Math.round(performance.now() - started);
    clearInterval(timer);
    const answers = fields.map(f => ({item: f.select.value, total: Number(f.total.value)}));
    completed.push(score(rounds[completed.length], answers, elapsed));
    get("roster").replaceChildren();
    if (completed.length === 1) prepare("next");
    else results();
  });

  function results() {
    window.removeEventListener("beforeunload", unfinished);
    const {savedMs, manual, planner} = comparison(completed);
    get("difference").textContent = savedMs === 0 ? "Both rounds took the same time."
      : seconds(Math.abs(savedMs)) + (savedMs > 0 ? " faster" : " slower") + " with the planner";
    get("accuracy").textContent = "Rooms with mistakes · " + manual.mistakes +
      " by hand, " + planner.mistakes + " with the planner";
    get("caveat").textContent = (leftTab ? "The page was hidden during a round. " : "") +
      "This is one personal comparison. Practice, pauses, different numbers and how closely you check the suggestions can affect the result.";
    completed.forEach(({mode, rows, elapsedMs, mistakes}, i) => {
      const block = document.createElement("section");
      block.append(text("h3", (i + 1) + ". " + methods[mode] + " · " + seconds(elapsedMs)));
      block.append(text("p", mistakes + " of " + rows.length + " rooms with mistakes", "note"));
      const header = text("div", "", "line labels");
      for (const label of ["Roster", "Your answer", "Correct answer", "Result"]) header.append(text("span", label));
      block.append(header);
      for (const {input, key, answer, missed} of rows) {
        const {room, students, cap, hold} = input;
        const line = text("div", "", "line");
        line.append(text("strong", room + " · " + students + " students · $" + cap + " cap · $" + hold + " hold"));
        for (const [label, result] of [["Your answer", answer], ["Correct answer", key]]) {
          const cell = document.createElement("span");
          cell.append(text("span", label + " ", "mini"), decision(result));
          line.append(cell);
        }
        line.append(text("b", missed ? "Missed" : "Correct", missed ? "wrong" : "right"));
        if (key.item === "stop") {
          const available = cap - hold;
          const minimum = students * 18;
          line.append(text("span", "$" + available + " available. Standard costs $" + minimum +
            ", so the room is $" + (minimum - available) + " short.", "deficit"));
        }
        block.append(line);
      }
      get("report").append(block);
    });
    show("results", "difference");
  }

  get("retry").addEventListener("click", () => {
    rounds = pair(Math.random, rounds[0].mode);
    completed = [];
    leftTab = false;
    get("report").replaceChildren();
    prepare("next");
  });
  get("print").addEventListener("click", () => window.print());
  prepare();
})();
