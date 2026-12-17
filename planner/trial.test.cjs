"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const {pair, score, comparison} = require("./trial.js");
const {plan} = require("./core.js");

test("randomize first method and alternate it on a repeat", () => {
  assert.deepEqual(pair(() => 0).map(r => r.mode), ["manual", "planner"]);
  assert.deepEqual(pair(() => 0.99).map(r => r.mode), ["planner", "manual"]);
  assert.equal(pair(() => 0, "manual")[0].mode, "planner");
  assert.equal(pair(() => 0.99, "planner")[0].mode, "manual");
});

test("matched rounds have identical edge cases, different rosters and an independent key", () => {
  let seed = 1275;
  const random = () => ((seed = (1664525 * seed + 1013904223) >>> 0) / 2 ** 32);
  for (let trial = 0; trial < 100; trial++) {
    const rounds = pair(random);
    const sizes = new Set();
    const margins = rounds.map(({rooms}) => {
      const planned = plan(rooms.map(r => r.input));
      assert.equal(rooms.length, 4);
      assert.deepEqual(rooms.map(r => r.key.item).sort(), ["premium", "standard", "standard", "stop"]);
      return rooms.map(({input, key}, i) => {
        sizes.add(input.students);
        const {item, total} = planned[i];
        assert.deepEqual(key, {item: item ?? "stop", total});
        const budget = input.cap - input.hold;
        return [key.item, input.hold, budget - input.students * (key.item === "premium" ? 20 : 18)];
      }).sort();
    });
    assert.deepEqual(margins[0], margins[1]);
    assert.equal(sizes.size, 8);
    assert.deepEqual(margins[0].map(m => m[2]).sort(), [-1, 0, 0, 5]);
  }
});

test("a wrong decision, amount or both cost one room each", () => {
  const [round] = pair(() => 0.75);
  const answers = round.rooms.map(r => ({...r.key}));
  const flip = answer => answer.item = answer.item === "stop" ? "standard" : "stop";
  assert.equal(score(round, answers, 12).mistakes, 0);
  flip(answers[0]);
  answers[1].total++;
  flip(answers[2]);
  answers[2].total++;
  const result = score(round, answers, 50);
  assert.equal(result.mistakes, 3);
  assert.deepEqual(result.rows.map(r => r.missed), [true, true, true, false]);
  assert.throws(() => score(round, [], 50));
  assert.throws(() => score(round, answers, -1));
  answers[0].total = NaN;
  assert.throws(() => score(round, answers, 50));
});

test("time comparisons retain slower planner rounds, zeroes and ties in either order", () => {
  for (const random of [() => 0, () => 0.9]) {
    const rounds = pair(random);
    for (const manual of [0, 7109, 17001]) {
      const records = rounds.map(r => score(r, r.rooms.map(room => room.key),
        r.mode === "manual" ? manual : 7109));
      const result = comparison(records);
      assert.equal(result.savedMs, manual - 7109);
      assert.equal(result.manual.elapsedMs, manual);
      assert.equal(result.planner.elapsedMs, 7109);
    }
  }
});
