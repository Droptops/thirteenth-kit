const test = require('node:test');
const assert = require('node:assert/strict');
const { audit } = require('./count.js');

test('empty rows report all missing, including zero-sized grades', () => {
  assert.deepEqual(audit([2, 0, 1, 0], []), {
    expected: 3, reported: 0, unique: 0, extra: 0, missing: 3, review: 3, clear: false,
    grades: [
      { grade: 'K', counts: [0, 0], missing: [[1, 2]], duplicate: [] },
      { grade: '1', counts: [], missing: [], duplicate: [] },
      { grade: '2', counts: [0], missing: [[1, 1]], duplicate: [] },
      { grade: '3', counts: [], missing: [], duplicate: [] }
    ]
  });
});

test('overlaps within and across shifts count all repeats and merge ranges', () => {
  const result = audit([6, 0, 0, 0], [
    { shift: 'A', grade: 'K', first: 1, last: 3 },
    { shift: 'A', grade: 'K', first: 2, last: 4 },
    { shift: 'B', grade: 'K', first: 2, last: 5 }
  ]);
  assert.deepEqual(result, {
    expected: 6, reported: 10, unique: 5, extra: 5, missing: 1, review: 4, clear: false,
    grades: [
      { grade: 'K', counts: [1, 3, 3, 2, 1, 0], missing: [[6, 6]], duplicate: [[2, 4]] },
      ...['1', '2', '3'].map(grade => ({ grade, counts: [], missing: [], duplicate: [] }))
    ]
  });
});

test('complete independent grade coverage is clear', () => {
  const result = audit([1, 1, 1, 1], ['K', '1', '2', '3'].map(grade =>
    ({ shift: 'B', grade, first: 1, last: 1 })));
  assert.deepEqual([result.expected, result.reported, result.unique, result.extra, result.missing, result.review, result.clear],
    [4, 4, 4, 0, 0, 0, true]);
  assert.equal(globalThis.KitCount.audit, audit);
});

test('invalid inputs throw RangeError', () => {
  const row = { shift: 'A', grade: 'K', first: 1, last: 1 };
  for (const [sizes, rows] of [
    [null, []], [Array(4), []], [[0, 0, 0, 0], []], [[1, 0, 0], []], [[1, 0, 0, 1000], []],
    [[1, 0, 0, -1], []], [[1.1, 0, 0, 0], []], [[1, 0, 0, 0], null],
    [[1, 0, 0, 0], Array(7993).fill(row)], [[1, 0, 0, 0], [null]],
    [[1, 0, 0, 0], [{ ...row, extra: true }]], [[1, 0, 0, 0], [{ ...row, shift: 'C' }]],
    [[1, 0, 0, 0], [{ ...row, grade: 1 }]], [[1, 0, 0, 0], [{ ...row, first: 0 }]],
    [[1, 0, 0, 0], [{ ...row, last: 2 }]], [[1, 0, 0, 0], [{ ...row, first: 2, last: 1 }]],
    [[1, 0, 0, 0], [{ ...row, first: '1' }]], [[1, 0, 0, 0], [{ ...row, grade: '1' }]]
  ]) assert.throws(() => audit(sizes, rows), RangeError);
});
