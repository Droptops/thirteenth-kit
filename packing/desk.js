"use strict";

const EXAMPLE = [52, 42, 63, 69];
const SUPPLIES = [
  { key: "glue", name: "Glue sticks", unit: "Elmer’s 0.21 oz · each", rates: [12, 6, 2, 2] },
  { key: "crayons", name: "Crayons", unit: "Crayola · box of 24", rates: [3, 1, 1, 1] },
  { key: "dry_erase", name: "Dry erase markers", unit: "Black broad-tip Expo · each", rates: [4, 4, 4, 4] },
  { key: "cases", name: "Plastic pencil boxes", unit: "9 × 6 × 3 · each", rates: [1, 1, 1, 1] },
  { key: "markers", name: "Markers", unit: "Box of 10", rates: [1, 0, 1, 0] },
  { key: "colored", name: "Colored pencils", unit: "Box of 12", rates: [0, 0, 0, 1] }
];

function count(value) {
  const text = String(value);
  const n = Number(text.replaceAll(",", ""));
  if (!/^(?:[0-9]+|[1-9][0-9]{0,2},[0-9]{3})$/.test(text) || n > 999999)
    throw new RangeError("Enter whole numbers from 0 to 999,999.");
  return n;
}

function plan(grades, stock = {}) {
  if (grades.length !== 4) throw new RangeError("Enter four grade counts.");
  const counts = Array.from(grades, count);
  const sum = values => values.reduce((total, n) => total + n, 0);
  const rows = SUPPLIES.map(item => {
    const totals = counts.map((n, i) => n * item.rates[i]);
    const need = sum(totals);
    const value = stock[item.key];
    const usable = value == null || value === "" ? null : count(value);
    const short = usable === null ? null : Math.max(0, need - usable);
    const spare = usable === null ? null : Math.max(0, usable - need);
    return { ...item, totals, need, usable, short, spare };
  });
  return { counts, kits: sum(counts), rows };
}

function csv({counts, rows}) {
  const grades = ["K", "1", "2", "3"];
  const fields = ["Supply", "Unit", ...grades.map(g => "Kits " + g),
    ...grades.map(g => "Per kit " + g), ...grades.map(g => "Total " + g),
    "Need", "Usable stock", "Short", "Spare"];
  const records = rows.map(r => [r.name, r.unit, ...counts, ...r.rates,
    ...r.totals, r.need, r.usable, r.short, r.spare]);
  return [fields, ...records].map(row => row.join(",")).join("\r\n") + "\r\n";
}

function init() {
  const byId = id => document.getElementById(id);
  const number = value => value.toLocaleString("en-US");
  const grades = EXAMPLE.map((_, i) => byId("g" + i));
  const labels = ["K", "Grade 1", "Grade 2", "Grade 3"];
  const tbody = byId("rows");
  for (const { key, name, unit, rates } of SUPPLIES) {
    // Only the fixed item descriptions go in markup. Edited values stay numeric.
    const row = tbody.insertRow();
    row.innerHTML = `<th scope="row">${name}<small>${unit}</small></th>
      ${rates.map((n, i) => `<td><span class="mobile">${labels[i]}</span><b></b><small>${n} each</small></td>`).join("")}
      <td class="need"><span class="mobile">Need</span><b></b></td>
      <td class="stock"><label><span class="mobile">Usable stock</span><input aria-label="Usable stock for ${name}" inputmode="numeric" autocomplete="off" id="${key}" placeholder="—"></label><span class="printed"></span></td>
      <td class="balance">—</td>`;
  }
  const inputs = [...document.querySelectorAll("input")];
  const read = (invalid = []) => plan(grades.map(el => el.value),
    Object.fromEntries(SUPPLIES.map(({ key }) => [key, invalid.includes(byId(key)) ? null : byId(key).value])));

  function update() {
    const invalid = inputs.filter(el => {
      if (el.value === "" && !el.required) return false;
      try { count(el.value); return false; }
      catch (e) { if (e instanceof RangeError) return true; throw e; }
    });
    for (const el of inputs) {
      el.setAttribute("aria-invalid", String(invalid.includes(el)));
      if (invalid.includes(el)) el.setAttribute("aria-describedby", "invalid");
      else el.removeAttribute("aria-describedby");
    }
    byId("invalid").hidden = !invalid.length;
    byId("invalid").textContent = invalid.length ?
      "Use whole numbers from 0 to 999,999. Enter 0 for any grade you’re skipping." : "";
    byId("export").disabled = byId("print").disabled = Boolean(invalid.length);
    const current = grades.some(el => invalid.includes(el)) ? null : read(invalid);
    byId("kits").textContent = current ? number(current.kits) : "—";
    [...tbody.rows].forEach((row, i) => {
      const data = current?.rows[i];
      const values = data ? [...data.totals, data.need] : [];
      row.querySelectorAll("b").forEach((cell, j) => {
        cell.textContent = data ? number(values[j]) : "—";
      });
      row.querySelector(".printed").textContent = data?.usable ?? "—";
      const result = row.querySelector(".balance");
      const badStock = invalid.includes(row.querySelector("input"));
      result.classList.toggle("add", badStock || Boolean(data?.short));
      result.textContent = badStock ? "Check count" : data?.usable == null ? "Unknown" :
        data.short ? number(data.short) + " short" :
        data.spare ? number(data.spare) + " spare" : "Exact";
    });
    const checked = current?.rows.filter(row => row.usable !== null) || [];
    const low = checked.filter(row => row.short).length;
    byId("status").textContent = invalid.length ? "Fix the highlighted counts before printing or downloading." :
      number(current.kits) + (current.kits === 1 ? " kit" : " kits") +
      " · " + checked.length + " of 6 supplies checked" + (checked.length ? " · " + low + " below target" : "");
  }
  function reset() {
    grades.forEach((el, i) => { el.value = EXAMPLE[i]; });
    SUPPLIES.forEach(({key}) => { byId(key).value = ""; });
    update();
  }
  byId("calculator").addEventListener("input", update);
  byId("reset").addEventListener("click", reset);
  byId("print").addEventListener("click", () => window.print());
  byId("export").addEventListener("click", () => {
    const sheet = new Blob(["\uFEFF", csv(read())], {type: "text/csv;charset=utf-8"});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(sheet);
    link.download = "my-k3-packing-sheet.csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });
  reset();
  byId("calculator").hidden = byId("reset").hidden = false;
}

if (typeof module !== "undefined") module.exports = { plan, csv, EXAMPLE };
if (typeof document !== "undefined") init();
