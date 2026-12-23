const { encode, merge } = require('./shifts.js');
const assert = require('node:assert/strict');
const test = require('node:test');
const rows = [['52','1-26','14-39'],['42','1-42',''],['63','1-63',''],['69','','1-69']];
const a = encode(rows,'A'), b = encode(rows,'B');

test('each file includes only its own ranges and expected counts', () => {
  assert.equal(a, 'KIT1 A\nK=52:1-26\n1=42:1-42\n2=63:1-63\n3=69:\n');
  assert.equal(b, 'KIT1 B\nK=52:14-39\n1=42:\n2=63:\n3=69:1-69\n');
  assert.deepEqual(merge([b,a]),rows);
  assert.deepEqual(merge([a.replaceAll('\n','\r\n'),b]),rows);
});

test('preserve repeats, blanks and gaps and normalize printed punctuation', () => {
  const data = [['012','1–2, 10,10','3-9'],['1','','1'],['0','',''],['0','','']];
  assert.deepEqual(merge([encode(data,'A'),encode(data,'B')])[0], ['12','1-2,10,10','3-9']);
});

test('reject mismatched, duplicate or malformed shift files', () => {
  for (const input of [[a], [a,b,b], [a,a], [b,b], [a,b.replace('42:','40:')],
    [a,b.replace('1=','3=')],[b,a.replace('1-26','=A1')],[a,b+'extra\n'],
    [a,'x'.repeat(17001)],[a,b.replace('KIT1','KIT2')]]) assert.throws(() => merge(input));
});

test('reject separators inside numbers and ranges outside the file counts', () => {
  assert.throws(() => encode([['52','1 2',''], ...rows.slice(1)],'A'), /grade K, shift A/);
  for (const text of ['0-11','52-40','42-53', '1,,3']) {
    assert.throws(() => merge([a,b.replace('14-39',text)]), /grade K, shift B/);
  }
});
