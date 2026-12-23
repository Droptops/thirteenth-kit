"use strict";

(() => {
  const el = id => document.getElementById(id);
  const tags = ["K", "1", "2", "3"];
  const initial = [[52,"1-26","14-39"], [42,"1-42",""], [63,"1-63",""], [69,"","1-69"]];
  const ticket = (grade, n) => grade + "-" + String(n).padStart(3, "0");
  const span = (grade, [a,b]) => ticket(grade,a) + (a === b ? "" : "–" + ticket(grade,b));
  const node = (name, text) => {
    const element = document.createElement(name);
    element.textContent = text;
    return element;
  };

  function read(rows) {
    const sizes = [], runs = [];
    rows.forEach(([size, a, b], i) => {
      const grade = tags[i];
      if (!/^\d{1,3}$/.test(size)) throw Error("Enter 0 to 999 bags for each grade.");
      sizes.push(Number(size));
      for (const [shift, text] of [["A",a], ["B",b]]) {
        const normal = KitShifts.normalize(text, size, grade, shift);
        if (!normal) continue;
        for (const run of normal.split(",")) {
          const [first,last=first] = run.split("-").map(Number);
          runs.push({shift, grade, first, last});
        }
      }
    });
    for (const shift of ["A", "B"])
      if (runs.filter(run => run.shift === shift).length > 3996) throw Error("Use up to 3996 ranges per shift.");
    if (!sizes.some(Boolean)) throw Error("Enter at least one expected bag.");
    return KitCount.audit(sizes, runs);
  }

  function draw(alternate) {
    const source = initial.map(row => row.slice());
    if (alternate) source[0][2] = "27-52";
    const result = read(source);
    el("bags").replaceChildren(...result.grades[0].counts.map((n,i) => {
      const cell = node("i", String(i+1).padStart(2,"0"));
      cell.className = n === 0 ? "gap" : n > 1 ? "repeat" : "";
      return cell;
    }));
    el("badge").classList.toggle("ok",result.clear);
    el("badge").textContent = result.clear ? "All marked" : "Hold";
    el("brange").textContent = alternate ? "27–52" : "14–39";
    el("readout").textContent = result.clear ? "All 52 marked once in this comparison." :
      "K-014–026 marked twice. K-040–052 unmarked.";
    el("toggle").textContent = alternate ? "Restore the recorded overlap" : "Compare with shift B at 27–52";
    el("toggle").onclick = () => draw(!alternate);
    el("toggle").disabled = false;
  }
  draw(false);

  const fields = tags.map(grade => {
    const row = node("div","");
    row.className = "fields";
    row.append(node("strong",grade === "K" ? "Kinder" : "Grade " + grade));
    const inputs = ["Expected","Shift A","Shift B"].map((label,i) => {
      const wrapper = node("label", label);
      const input = node("input","");
      input.setAttribute("aria-label","Grade " + grade + " " + label);
      input.autocomplete = "off";

      if (!i) input.inputMode = "numeric";
      input.addEventListener("input", update);
      const printed = node("span", "");
      printed.className = "print-value";
      wrapper.append(input, printed);
      row.append(wrapper);
      return input;
    });
    el("inputs").append(row);
    return inputs;
  });
  const values = () => fields.map(row => row.map(input => input.value));
  function download(text, name, type) {
    const link = node("a","");
    link.href = URL.createObjectURL(new Blob([text],{type}));
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href),1000);
  }
  let sampleMode = false;
  const status = el("mergeStatus");
  const picker = el("pairFile");
  let pending = null, revision = 0;
  function cancel() {
    revision++;
    pending = null;
    picker.value = "";
    el("apply").hidden = true;
    status.textContent = "";
  }
  picker.onchange = async () => {
    const files = Array.from(picker.files);
    cancel();
    const version = revision;
    try {
      if (files.length !== 2 || files.some(file => file.size > 17000))
        throw Error("Select one A file and one B file together. Maximum 17 KB each.");
      const texts = await Promise.all(files.map(file => file.text()));
      if (revision !== version) return;
      const rows = KitShifts.merge(texts);
      const result = read(rows);
      const totals = rows.map((row,i) => tags[i] + " = " + row[0]).join(", ");
      status.textContent = "Preview · " + totals + " · " + result.reported + " marks · " +
        result.review + " IDs for review. Replace the current entries only after checking both files.";
      pending = rows;
      el("apply").hidden = false;
    } catch (e) {
      if (revision === version) status.textContent = "Import stopped. " + e.message;
    }
  };
  el("apply").onclick = () => {
    if (!pending) return;
    fields.forEach((row,i) => row.forEach((input,j) => { input.value = pending[i][j]; }));
    setMode(false);
    update();
    status.textContent = "Loaded A and B. Review the register below.";
  };
  for (const shift of ["A","B"]) el(shift.toLowerCase()+"File").onclick = () => {
    if (sampleMode) return;
    try {
      download(KitShifts.encode(values(),shift), "kit-shift-"+shift+".txt", "text/plain;charset=utf-8");
    } catch (e) { status.textContent = "Save stopped. " + e.message; }
  };
  let report;
  function update() {
    cancel();
    const output = el("out");
    output.classList.remove("ok");
    el("save").disabled = el("print").disabled = true;
    for (const shift of ["A", "B"]) {
      try { KitShifts.encode(values(), shift); el(shift.toLowerCase()+"File").disabled = sampleMode; }
      catch (_) { el(shift.toLowerCase()+"File").disabled = true; }
    }
    fields.forEach(row => row.forEach(input => { input.nextElementSibling.textContent = input.value || "—"; }));
    report = null;
    try {
      const results = read(values());
      const {expected, reported, unique, review, grades, clear} = results;
      output.classList.toggle("ok",clear);
      output.replaceChildren(node("strong", clear ? "Every ID marked once" :
        "Hold · Review " + review + (review === 1 ? " ID" : " IDs")),
        node("p", reported + " marks · " + unique + " distinct IDs · " + expected + " expected"));
      for (const {grade, missing, duplicate} of grades) {
        for (const [what, runs] of [["Compare checklists",duplicate],["Locate and verify",missing]]) {
          if (runs.length) output.append(node("p",what + " · " + runs.map(r => span(grade, r)).join(", ")));
        }
      }
      report = results;
      el("save").disabled = el("print").disabled = false;
    } catch (e) {
      output.textContent = e.message;
    }
  }
  function setMode(sample) {
    sampleMode = sample;
    el("mode").textContent = sample ? "Sample mode · Example data. Start blank to enter your own shifts and save files." : "Your register · Blank or imported data";
  }
  function load(blank) {
    setMode(!blank);
    fields.forEach((row,i) => row.forEach((input,j) => {
      input.value = blank ? (j ? "" : "0") : initial[i][j];
    }));
    update();
  }
  el("empty").onclick = () => { load(true); fields[0][0].select(); };
  el("example").onclick = () => load(false);
  el("print").onclick = () => { update(); if (report) window.print(); };
  el("save").onclick = () => {
    update();
    if (!report) return;
    const lines = ["Report,Bag,Marks,Action"];
    for (const {grade,counts} of report.grades) counts.forEach((n,i) => {
      // Use a non-date prefix even for numeric grades in spreadsheet applications.
      lines.push([(sampleMode ? "EXAMPLE " : "") + (report.clear ? "ALL MARKED" : "HOLD"), "Bag " + ticket(grade,i+1), n,
                  n > 1 ? "Compare both checklists" : n ? "Marked once" : "Locate and verify bag"].join(","));
    });
    download(lines.join("\r\n")+"\r\n", sampleMode ? "sample-bag-register.csv" : "my-bag-register.csv", "text/csv;charset=utf-8");
  };
  el("editor").hidden = false;
  load(true);
  // The replay never writes into the coordinator's own register.
  const replay = el("replay");
  if (replay) {
    replay.onclick = () => {
      const captured = ["A","B"].map(s => el("record"+s).content.textContent);
      const r = read(KitShifts.merge(captured));
      const panel = el("flags");
      panel.replaceChildren(node("strong", r.reported + " marks · " + r.unique + " distinct IDs"));
      for (const {grade, counts} of r.grades) {
        for (const [what, flag] of [["Marked twice", n => n === 2], ["Not marked", n => n === 0]]) {
          const ids = counts.flatMap((n,i) => flag(n) ? [ticket(grade,i+1)] : []);
          if (ids.length) panel.append(node("p", what + " · " + ids.join(", ")));
        }
      }
      panel.hidden = !panel.hidden;
      replay.setAttribute("aria-expanded", String(!panel.hidden));
      replay.textContent = panel.hidden ? "Check the two files" : "Hide the result";
    };
    replay.disabled = false;
  }
  function reveal() {
    if (location.hash === "#combine") el("combine").open = true;
  }
  window.addEventListener("hashchange", reveal);
  reveal();
})();
