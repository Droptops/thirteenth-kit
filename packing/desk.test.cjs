const test = require("node:test");
const assert = require("node:assert/strict");
const { plan, EXAMPLE, csv } = require("./desk.js");

test("NCES 2025–26 enrollment times selected K–3 quantities", () => {
  const { kits, rows } = plan(EXAMPLE, { glue: 1356 });
  assert.equal(kits, 226);
  assert.deepEqual(rows.map(r => r.totals), [
    [624, 252, 126, 138], [156, 42, 63, 69], [208, 168, 252, 276],
    [52, 42, 63, 69], [52, 0, 63, 0], [0, 0, 0, 69]
  ]);
  assert.deepEqual(rows.map(r => r.need), [1140, 330, 904, 226, 115, 69]);
  const glue = rows[0];
  assert.equal(glue.spare, 216);
  assert.deepEqual(glue.totals.map((total,i) => total - 6 * EXAMPLE[i]), [312, 0, -252, -276]);
});

test("missing, empty, zero, matching and excess inventory stay distinct", () => {
  const { rows } = plan([1, 0, 0, 0], { glue: "", dry_erase: 0, cases: 1, markers: 2 });
  assert.deepEqual(rows.map(r => r.short), [null, null, 4, 0, 0, null]);
  assert.deepEqual(rows.map(r => r.spare), [null, null, 0, 0, 1, null]);
  assert.ok(plan([0, 0, 0, 0]).rows.every(row => row.need === 0));
});

test("invalid counts cannot silently change the plan", () => {
  for (const n of ["", " ", "1.5", "-1", "1e3", "12x", "1,35", "1,2,3", "=2+2", "+1", Infinity, 1000000]) {
    assert.throws(() => plan([0, n, 0, 0]), RangeError);
    if (n !== "") assert.throws(() => plan(EXAMPLE, { glue: n }), RangeError);
  }
  assert.throws(() => plan([1, 2, 3]), RangeError);
});

test("formatted stock can be copied from the example without changing CSV columns", () => {
  const result = plan(EXAMPLE, {glue: "1,356"});
  assert.equal(result.rows[0].spare, 216);
  assert.equal(csv(result), csv(plan(EXAMPLE, {glue: 1356})));
});

test("calculator quantities match the source extract for the published sheet", () => {
  const source = require("./sources.json");
  assert.deepEqual(EXAMPLE, source.enrollment);
  const rates = Object.fromEntries(plan(EXAMPLE).rows.map(item => [item.key, item.rates]));
  assert.deepEqual(rates, source.items);
});

test("export preserves edited grade totals, units and unknown stock", () => {
  const lines = csv(plan([0, 0, 0, 3], { glue: "5" })).trim().split("\r\n");
  assert.equal(lines.length, 7);
  assert.ok(lines.every(line => line.split(",").length === 18));
  assert.match(lines[1], /,0,0,0,3,12,6,2,2,0,0,0,6,6,5,1,0$/);
  assert.match(lines[6], /Box of 12,.*3,3,,,$/);
});
