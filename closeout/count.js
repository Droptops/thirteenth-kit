(function (root) {
  'use strict';

  const labels = ['K', '1', '2', '3'];
  const invalid = () => { throw new RangeError('Invalid coverage input'); };

  function ranges(counts, predicate) {
    const result = [];
    let first = null;
    for (let i = 0; i <= counts.length; i++) {
      if (i < counts.length && predicate(counts[i])) {
        if (first === null) first = i + 1;
      } else if (first !== null) {
        result.push([first, i]);
        first = null;
      }
    }
    return result;
  }

  function audit(sizes, rows) {
    if (!Array.isArray(sizes) || sizes.length !== 4 ||
        !Array.from(sizes).every(n => Number.isInteger(n) && n >= 0 && n <= 999) ||
        sizes.reduce((a, b) => a + b, 0) === 0 ||
        !Array.isArray(rows) || rows.length > 7992) invalid();
    const counts = sizes.map(n => Array(n).fill(0));
    let reported = 0;
    for (const row of rows) {
      if (row === null || typeof row !== 'object' || Array.isArray(row) ||
          Reflect.ownKeys(row).length !== 4 ||
          !['shift', 'grade', 'first', 'last'].every(k => Object.hasOwn(row, k)) ||
          (row.shift !== 'A' && row.shift !== 'B')) invalid();
      const grade = labels.indexOf(row.grade);
      if (grade < 0 || !Number.isInteger(row.first) || !Number.isInteger(row.last) ||
          row.first < 1 || row.last < row.first || row.last > sizes[grade]) invalid();
      reported += row.last - row.first + 1;
      for (let i = row.first - 1; i < row.last; i++) counts[grade][i]++;
    }
    let unique = 0;
    let missing = 0;
    let review = 0;
    const grades = labels.map((grade, i) => {
      for (const count of counts[i]) {
        if (count > 0) unique++;
        else missing++;
        if (count !== 1) review++;
      }
      return { grade, counts: counts[i], missing: ranges(counts[i], n => n === 0),
        duplicate: ranges(counts[i], n => n > 1) };
    });
    const expected = sizes.reduce((a, b) => a + b, 0);
    return { expected, reported, unique, extra: reported - unique, missing, review,
      clear: review === 0, grades };
  }

  const KitCount = { audit };
  root.KitCount = KitCount;
  if (typeof module !== 'undefined' && module.exports) module.exports = KitCount;
})(globalThis);
