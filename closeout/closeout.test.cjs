const test = require('node:test');
const assert = require('node:assert/strict');
const count = require('./count.js');
const shifts = require('./shifts.js');

test('two maximum single-ID shifts merge and audit without truncation', () => {
  const marks = Array.from({length: 999}, (_, i) => String(i + 1)).join(',');
  const rows = Array.from({length: 4}, () => ['999', marks, marks]);
  const files = ['A', 'B'].map(s => shifts.encode(rows, s));
  const merged = shifts.merge(files);
  assert.deepEqual(merged, rows);
  const runs = merged.flatMap(([size, a, b], i) => [a, b].flatMap((text, j) => text.split(',').map(n => ({shift: ['A', 'B'][j], grade: ['K', '1', '2', '3'][i], first: +n, last: +n}))));
  const result = count.audit([999, 999, 999, 999], runs);
  assert.equal(result.reported, 7992);
  assert.equal(result.unique, 3996);
  assert.equal(result.review, 3996);
});

test('shift saves validate only their own column and all expected counts', () => {
  const rows = [['3', '1-3', 'bad'], ['0', '', ''], ['0', '', ''], ['0', '', '']];
  assert.match(shifts.encode(rows, 'A'), /^KIT1 A\nK=3:1-3\n/);
  assert.throws(() => shifts.encode(rows, 'B'));
  rows[0][1] = 'bad'; rows[0][2] = '1-3';
  assert.match(shifts.encode(rows, 'B'), /^KIT1 B\nK=3:1-3\n/);
  rows[0][0] = '1000';
  assert.throws(() => shifts.encode(rows, 'B'));
});

test('overlong ranges and excess ranges are rejected rather than clipped', () => {
  assert.throws(() => shifts.normalize('1,'.repeat(2000) + '1', '999', 'K', 'A'), /4000/);
  const rows = Array.from({length: 4}, () => ['999', '1,'.repeat(999) + '1', '']);
  assert.throws(() => shifts.encode(rows, 'A'), /3996/);
});

test('merge requires matching counts and distinct shifts', () => {
  const a = shifts.encode([['1','1',''], ...Array.from({length: 3}, () => ['0','',''])], 'A');
  const b = shifts.encode([['2','','1'], ...Array.from({length: 3}, () => ['0','',''])], 'B');
  assert.throws(() => shifts.merge([a,b]), /disagree/);
  assert.throws(() => shifts.merge([a,a]), /one file from A/);
});
