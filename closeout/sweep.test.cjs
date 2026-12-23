// Hold grade totals constant. Use interval intersection as an independent oracle.
const test = require('node:test');
const assert = require('node:assert/strict');
const { audit } = require('./count.js');

test('all placements of two near-half runs in one grade, with all grade totals correct', () => {
  const labels = ['K','1','2','3'], sizes = [52,42,63,69];
  let clean = 0, flagged = 0;
  for (const [i,n] of sizes.entries()) {
    const grade = labels[i], a = Math.floor(n/2), b = n-a;
    const full = labels.flatMap((g,j) => j === i ? [] :
      [{shift:'A', grade:g, first:1, last:sizes[j]}]);
    for (let x=1; x<=n-a+1; x++) {
      for (let y=1; y<=n-b+1; y++) {
        const overlap = Math.max(0, Math.min(x+a,y+b)-Math.max(x,y));
        const result = audit(sizes, [...full,
          {shift:'A', grade, first:x, last:x+a-1},
          {shift:'B', grade, first:y, last:y+b-1}]);
        assert.equal(result.expected, 226);
        assert.equal(result.reported, result.expected);
        assert.equal(result.grades[i].counts.reduce((sum,m) => sum+m,0), n);
        assert.equal(result.unique, 226-overlap);
        assert.equal(result.extra, overlap);
        assert.equal(result.missing, overlap);
        assert.equal(result.review, 2*overlap);
        assert.equal(result.clear, overlap === 0);
        if (result.clear) clean++; else flagged++;
      }
    }
  }
  assert.deepEqual({clean,flagged}, {clean:8,flagged:3521});
});

test('all nonempty adjacent splits of every grade in either order clear', () => {
  const sizes = [52,42,63,69], labels = ['K','1','2','3'];
  let clear = 0;
  for (const [i,n] of sizes.entries()) {
    for (let split=1; split<n; split++) {
      for (const [first,second] of [['A','B'],['B','A']]) {
        const runs = labels.flatMap((grade,j) => i === j ?
          [{shift:first,grade,first:1,last:split},{shift:second,grade,first:split+1,last:n}] :
          [{shift:first,grade,first:1,last:sizes[j]}]);
        const result = audit(sizes,runs);
        assert.equal(result.clear,true);
        assert.equal(result.unique,226);
        clear++;
      }
    }
  }
  assert.equal(clear,444);
});
