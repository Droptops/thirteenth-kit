"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const {spawnSync} = require("node:child_process");
const cli = require.resolve("./worksheet.cjs");
const header = "room,students,cap,hold";
const roster = '\uFEFF"room","students",cap,hold\r\n"R7",12,240,0\r\nB,"13",240,6\r\nA,13,240,7';

function worksheet(input, ...args) {
  const result = spawnSync(process.execPath, [cli, ...args], {
    input, encoding:"utf8", timeout:10000,
  });
  assert.ifError(result.error);
  return result;
}

test("manual worksheet only normalizes the roster and preserves row order", () => {
  const result = worksheet(roster, "manual");
  assert.equal(result.status, 0);
  assert.equal(result.stderr, "");
  assert.equal(result.stdout, header + "\nR7,12,240,0\nB,13,240,6\nA,13,240,7\n");
});

test("assisted worksheet appends premium, standard and stop with totals", () => {
  const result = worksheet(roster, "assisted");
  assert.equal(result.status, 0);
  assert.equal(result.stderr, "");
  assert.equal(result.stdout, header + ",suggested_item,suggested_total\n" +
    "R7,12,240,0,premium,240\nB,13,240,6,standard,234\nA,13,240,7,stop,0\n");
});

test("worksheet errors leave stdout empty and keep inputs private", () => {
  for (const [input, args, reason] of [
    [roster, [], /Usage/],
    [roster, ["private"], /Usage/],
    [roster, ["manual", "private"], /Usage/],
    [roster + "\nprivate,1,20,0", ["manual"], /Row 5/],
    [roster + "\nZ,1,=private,0", ["assisted"], /Row 5/],
    ["\uFEFF" + roster, ["assisted"], /header/],
    [Buffer.from([0xff, 0xfe, 0x01]), ["manual"], /UTF-8/],
    ["\uFEFF" + "x".repeat(65534), ["assisted"], /64 KiB/],
  ]) {
    const result = worksheet(input, ...args);
    assert.equal(result.status, 1);
    assert.equal(result.stdout, "");
    assert.match(result.stderr, reason);
    assert.doesNotMatch(result.stderr, /private|R7/);
  }
});
