"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const vm = require("node:vm");
const {parse, plan} = require("./core.js");

const header = "room,students,cap,hold";
const example = header + "\nA,12,240,0\nB,13,240,0\nC,13,240,7\n";

test("the plain script works without a module loader or network", () => {
  const window = {};
  vm.runInNewContext(readFileSync(require.resolve("./core.js"), "utf8"), {window});
  const browser = window.KitPlanner;
  assert.ok(Object.isFrozen(browser));
  assert.equal(JSON.stringify(browser.plan(browser.parse(example))), JSON.stringify(plan(parse(example))));
});

test("the same $240 cap supports three different decisions", () => {
  const rows = parse(example);
  rows.forEach(Object.freeze);
  assert.deepEqual(plan(Object.freeze(rows)), [
    {room:"A", students:12, cap:240, hold:0, available:240, status:"ready", item:"premium", total:240, gap:0},
    {room:"B", students:13, cap:240, hold:0, available:240, status:"review", item:"standard", total:234, gap:0},
    {room:"C", students:13, cap:240, hold:7, available:233, status:"short", item:null, total:0, gap:1},
  ]);
});

test("UTF-8 BOM, quoted fields, common line endings and optional terminator", () => {
  for (const eol of ["\r\n", "\n", "\r"]) {
    for (const terminator of ["", eol]) {
      const csv = '\uFEFF"room",students,"cap",hold' + eol + '"ART002","500",1000000,"0"' + terminator;
      assert.deepEqual(parse(csv), [{room:"ART002", students:500, cap:1000000, hold:0}]);
    }
  }
});

test("invalid header, duplicate codes, empty rows and inconsistent records fail the whole sheet", () => {
  for (const input of [
    null, 42, "", "\n", header, header + "\n", header.toUpperCase() + "\nA,1,20,0",
    "room,students,hold,cap\nA,1,0,20", "room, students,cap,hold\nA,1,20,0",
    "room,students,cap,hold,name\nA,1,20,0,Smith", example + "A,2,40,0",
    example + "\n", example + "\nD,1,20,0", example + "D,1,20", example + "D,1,20,0,",
    example + "D,1,20,", example + "D,1,,0", example + "D,,20,0", example + ",1,20,0",
    example + 'D,"1,20",0', example + '"D,1,20,0', example + '"D""",1,20,0',
    example + '"D\nE",1,20,0', example + 'D,1,20,0"', example + "\uFEFFD,1,20,0",
    example + "D,1,20,0\u0000", example + "D,1,20,0\u2028",
  ]) assert.throws(() => parse(input));
  assert.throws(() => parse(example + "A,2,40,0"), /Row 5.*unique/);
});

test("reject spreadsheet formulas, arbitrary names and noncanonical figures without echoing them", () => {
  for (const room of ["=SUM(1)", "+R", "-R", "@R", " R", "R ", "R42B", "1R", "ABCD", "R0000",
    "r1", "A\t", "Α", "Ａ", "R2\u200B", "<img>", "Ada Smith", "a@example.org"]) {
    assert.throws(() => parse(example + room + ",1,20,0"), /Row 5.*anonymous/);
  }
  for (const token of ["1.00", ".5", "1e2", "-1", "+1", "01", "0x10", "1 ", " 1", "\t1",
    "١", "$20", "1_000", "Infinity", "NaN", "=", "=1+1", '"=1+1"', "9".repeat(400)]) {
    for (const index of [1, 2, 3]) {
      const fields = ["D", "1", "20", "0"];
      fields[index] = token;
      assert.throws(() => parse(example + fields.join(",")), /Row 5/);
    }
  }
  for (const input of ["PrivateData,1,20,0", "R,1,=PrivateData,0", "R,1,20,0,PrivateData"]) {
    assert.throws(() => parse(example + input), err => !err.message.includes("PrivateData"));
  }
});

test("file and row limits include a BOM and exclude the header", () => {
  const large = Array.from({length:200}, (_, i) => "R" + i + ",1,20,0");
  assert.equal(plan(parse([header, ...large].join("\n"))).length, 200);
  assert.throws(() => parse([header, ...large, "Z,2,40,0"].join("\n")), /200/);
  assert.throws(() => parse("x".repeat(65537)), /64 KiB/);
  assert.throws(() => parse("\uFEFF" + "x".repeat(65534)), /64 KiB/);
});

test("all numeric boundaries and hold priority", () => {
  for (const row of ["R,0,20,0", "R,501,20,0", "R,1,1000001,0", "R,1,19,20"]) {
    assert.throws(() => parse(example + row), /Row 5/);
  }
  for (let n = 1; n <= 500; n++) {
    for (const [available, status] of [
      [0, "short"], [18*n - 1, "short"], [18*n, "review"],
      [20*n - 1, "review"], [20*n, "ready"], [20*n + 1, "ready"],
    ]) {
      for (const hold of [0, 17]) {
        const [decision] = plan([{room:"R17", students:n, cap:available+hold, hold}]);
        assert.equal(decision.status, status);
        assert.equal(decision.available, available);
        assert.equal(decision.gap, Math.max(0, 18*n - available));
        assert.equal(decision.total, {ready:20, review:18, short:0}[status] * n);
        assert.ok(decision.total + hold <= decision.cap);
      }
    }
  }
});

test("direct calls revalidate input and discard unrelated columns", () => {
  const [row] = parse(example);
  for (const rows of [null, "ABC", [], [row, row], [undefined], [null], Array(1), Array(201),
    [{...row, room:"A\n"}], [{...row, room:["A"]}], [{...row, students:"1"}],
    [{...row, cap:Infinity}], [{...row, cap:NaN}], [{...row, hold:0.01}], [{...row, hold:241}],
  ]) assert.throws(() => plan(rows));
  assert.deepEqual(plan([{...row, name:"private"}]), plan([row]));
});
