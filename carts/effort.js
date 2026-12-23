// A visitor's assumptions are optional. Never infer timing from the replay.
(() => {
  const byId = id => document.getElementById("effort-" + id);
  const cohort = byId("cohort");
  const avoided = byId("line");
  const sorting = byId("sort");
  const result = byId("result");
  // Each row compares the same orders in carts/results.json with arrival order.
  const counts = {all: [5640, 4926, 2124], small: [508, 8, 8]};
  const fmt = n => n.toLocaleString("en-US");
  function update() {
    const [orders, lines, moved] = counts[cohort.value];
    byId("count").textContent = fmt(lines) + " fewer lines × seconds saved per line, minus " +
      fmt(moved) + " changed orders × extra seconds per order.";
    if (![avoided, sorting].every(i => i.value !== "" && i.validity.valid)) {
      result.textContent = "Enter both times in seconds, from 0 to 3,600 in steps of 0.1.";
      return;
    }
    // Integer tenths keep equal assumptions at an exact tie.
    const delta = lines * Math.round(10 * avoided.valueAsNumber) - moved * Math.round(10 * sorting.valueAsNumber);
    if (delta === 0) {
      result.textContent = "With those assumptions, the two lists take the same time.";
      return;
    }
    const minutes = Math.abs(delta) / (6 * orders);
    const size = minutes < 0.1 ? "under 0.1" : "about " + minutes.toFixed(1);
    result.textContent = "With those assumptions, " + size + " min " +
      (delta > 0 ? "saved" : "added") + " per 100 orders versus arrival order.";
  }
  for (const field of [avoided, sorting, cohort]) field.addEventListener("input", update);
  update();
  document.getElementById("effort").hidden = false;
})();
