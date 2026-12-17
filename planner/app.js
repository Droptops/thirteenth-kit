"use strict";

(() => {
  const $ = id => document.getElementById(id);
  const usd = n => "$" + n.toLocaleString("en-US");
  const sample = "room,students,cap,hold\nA,12,240,0\nB,13,240,0\nC,13,240,7\n";
  const reviewed = new Set();
  let generation = 0, rows = [], editing, isExample, dirty = false;

  function el(tag, cls, ...contents) {
    const node = document.createElement(tag);
    node.className = cls;
    node.append(...contents);
    return node;
  }

  function note(message = "") {
    $("message").hidden = !message;
    $("message").textContent = message;
  }

  window.addEventListener("beforeunload", event => {
    if (!dirty) return;
    event.preventDefault();
    event.returnValue = true;
  });

  function reset() {
    generation++;
    rows = [];
    dirty = false;
    $("restore").hidden = true;
    reviewed.clear();
    if ($("editor").open) $("editor").close();
    editing = null;
    $("workspace").hidden = $("clear").hidden = true;
    $("handoff").open = false;
    for (const id of ["totals", "rooms", "source", "hint", "editTitle", "explain", "issue", "target", "command"]) {
      $(id).replaceChildren();
    }
    $("amount").value = $("file").value = "";
    note();
    return generation;
  }

  function included(row) {
    return row.status === "ready" || (row.status === "review" && reviewed.has(row.room));
  }

  function updateCommand() {
    const code = $("target").value;
    const room = rows.find(r => r.room === code);
    $("command").textContent = !room || room.gap
      ? "This room is short. Adjust the hold or choose another room."
      : 'bash drive/live.sh --watch --pace 2 --csv "$HOME/Downloads/kit-roster.csv" --room ' + room.room;
  }
  $("target").onchange = updateCommand;

  function updateSummary() {
    const previous = $("target").value;
    $("target").replaceChildren(...rows.map(r => new Option(r.room, r.room)));
    const preferred = rows.find(r => r.room === previous) || rows.find(r => !r.gap && r.status === "review")
      || rows.find(r => !r.gap) || rows[0];
    if (preferred) $("target").value = preferred.room;
    updateCommand();
    const count = fn => rows.reduce((total, row) => total + fn(row), 0);
    const stats = [
      [count(r => included(r) ? r.students : 0) + " / " + count(r => r.students), "Kits in plan"],
      [usd(count(r => included(r) ? r.total : 0)), "Planned cost"],
      [count(r => r.status === "review" && !included(r) ? 1 : 0), "Rooms to review"],
      [usd(count(r => r.gap)), "Funding gap"]
    ];
    $("totals").replaceChildren(...stats.map(([number, title]) =>
      el("div", "", el("strong", "", String(number)), el("span", "", title))));
    const short = count(r => r.status === "short" ? 1 : 0);
    const hint = [];
    if (isExample && rows[2].hold === 7) hint.push("Try changing C’s hold from $7 to $6.");
    if (short) hint.push(short === 1 ? "One room needs more funding." : short + " rooms need more funding.");
    if (stats[2][0]) hint.push("Review each switch to standard to include those kits.");
    $("hint").textContent = hint.join(" ") || "Every student is covered in this draft.";
  }

  function editHold(row, index) {
    editing = index;
    $("editTitle").textContent = "Room " + row.room + " hold";
    $("explain").textContent = "Reserve up to " + usd(row.cap) + " for other costs. Changing this amount resets the room’s review.";
    $("issue").textContent = "";
    $("amount").value = String(row.hold);
    $("editor").showModal();
    $("amount").select();
  }

  function renderRoom(row, i) {
    const {room, students, cap, hold, available, total, item, gap} = row;
    const ok = included(row);
    const change = el("button", "text", "Edit hold");
    change.setAttribute("aria-label", "Edit hold for room " + room);
    change.addEventListener("click", () => editHold(row, i));
    const info = el("div", "budget", el("span", "", usd(cap) + " cap − " + usd(hold) + " hold"),
                    el("strong", "", usd(available) + " available"), change);
    const detail = gap ? usd(students * 18) + " needed for standard" : students + " × " + usd(total / students) + " " + item;
    const cost = gap ? usd(gap) + " short" : usd(total) + (ok ? " in plan" : " proposed");
    const status = gap ? "Set aside" : ok ? (item === "premium" ? "In plan" : "Reviewed") : "Needs review";
    const decision = el("div", "decision", el("span", "badge", status));
    if (row.status === "review") {
      const btn = el("button", "review", ok ? "Undo review" : "Include standard");
      btn.setAttribute("aria-label", btn.textContent + " for room " + room + " · " + usd(total));
      btn.addEventListener("click", () => {
        dirty = true;
        if (ok) reviewed.delete(room);
        else reviewed.add(room);
        redraw(i, ".review");
      });
      decision.append(btn);
    }
    return el("article", gap ? "short" : ok ? "included" : "pending",
      el("div", "room", el("h3", "", "Room " + room), el("span", "", students + (students === 1 ? " student" : " students"))),
      info, el("div", "choice", el("span", "", detail), el("strong", "", cost)), decision);
  }

  function redraw(i, focus) {
    const fresh = renderRoom(rows[i], i);
    $("rooms").children[i].replaceWith(fresh);
    updateSummary();
    fresh.querySelector(focus).focus({preventScroll:true});
  }

  $("editForm").onsubmit = e => {
    e.preventDefault();
    const value = $("amount").value, i = editing;
    const row = rows[i];
    if (!/^(0|[1-9][0-9]*)$/.test(value) || Number(value) > row.cap) {
      $("issue").textContent = "Enter a whole dollar amount from 0 to " + row.cap + " with no leading zeroes.";
      $("amount").focus();
      return;
    }
    if (Number(value) !== row.hold) {
      dirty = true;
      rows[i] = KitPlanner.plan([{...row, hold:Number(value)}])[0];
      reviewed.delete(row.room);
    }
    $("editor").close();
    redraw(i, ".text");
  };
  $("cancel").onclick = () => $("editor").close();

  function reveal(node) {
    node.focus({preventScroll:true});
    const box = node.getBoundingClientRect();
    if (box.top < 0 || box.bottom > innerHeight - 100) node.scrollIntoView({block:"start"});
  }

  function showDraft(focus = true) {
    note();
    $("restore").hidden = true;
    $("workspace").hidden = $("clear").hidden = false;
    if (focus) reveal($("draft"));
  }

  async function load(file, focus = true) {
    const ticket = ++generation;
    $("file").value = "";
    $("workspace").hidden = $("restore").hidden = true;
    $("clear").hidden = false;
    try {
      if (file && file.size > 65536) throw new Error("Choose a CSV of at most 64 KiB.");
      let text = sample;
      if (file) {
        note("Reading the roster…");
        try {
          text = new TextDecoder("utf-8", {fatal:true, ignoreBOM:true}).decode(await file.arrayBuffer());
        } catch {
          throw new Error("Could not read a UTF-8 CSV. Export your sheet as CSV and try again.");
        }
      }
      if (ticket !== generation) return;
      const next = KitPlanner.plan(KitPlanner.parse(text));
      if (dirty && !confirm("Replace your edited draft? Save a plan CSV first if you need a copy.")) {
        showDraft();
        return;
      }
      reset();
      rows = next;
      isExample = !file;
      $("source").textContent = (isExample ? "Example" : "Your roster") + " · " + rows.length +
        (rows.length === 1 ? " classroom" : " classrooms");
      $("rooms").replaceChildren(...rows.map(renderRoom));
      updateSummary();
      showDraft(focus);
    } catch (e) {
      if (ticket !== generation) return;
      note(e.message + (rows.length ? " Previous draft unchanged." : ""));
      $("restore").hidden = !rows.length;
      reveal($("message"));
    }
  }

  $("choose").onclick = () => $("file").click();
  $("file").onchange = e => { if (e.target.files.length) load(e.target.files[0]); };
  $("restore").onclick = () => showDraft();
  $("clear").onclick = () => {
    if (dirty && !confirm("Discard this edited draft and clear the roster?")) return;
    reset();
    $("choose").focus();
  };
  $("example").onclick = () => load();
  $("print").onclick = () => { if (rows.length && !$("workspace").hidden) window.print(); };
  function save(rosterOnly) {
    if (!rows.length || $("workspace").hidden) return;
    const data = [rosterOnly ? "room,students,cap,hold" :
      "room,students,cap,hold,available,decision,proposed_item,proposed_usd,planned_kits,planned_usd,gap_usd"];
    for (const r of rows) {
      if (rosterOnly) {
        data.push([r.room, r.students, r.cap, r.hold].join(","));
        continue;
      }
      const ok = included(r);
      const decision = !ok ? r.status : r.item === "standard" ? "reviewed" : "ready";
      data.push([r.room, r.students, r.cap, r.hold, r.available, decision, r.item || "none",
                 r.total, ok ? r.students : 0, ok ? r.total : 0, r.gap].join(","));
    }
    const link = el("a", "");
    link.href = URL.createObjectURL(new Blob([data.join("\r\n") + "\r\n"], {type:"text/csv"}));
    link.download = rosterOnly ? "kit-roster.csv" : "draft-kit-plan.csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  $("download").onclick = () => save(false);
  $("saveRoster").onclick = () => save(true);
  if (window.KitPlanner) {
    $("choose").disabled = $("example").disabled = false;
    if (new URLSearchParams(location.search).has("example")) load(null, false);
  } else note("The planner did not load. Open the complete site and try again.");
})();
