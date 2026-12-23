// Two small, plain text files. No active content, identities or automatic uploads.
(function (root) {
  'use strict';
  const tags = ['K','1','2','3'];
  const invalid = () => { throw Error('Choose two unedited KIT1 shift files from this tool.'); };
  function normalize(text, size, grade, shift) {
    if (text.length > 4000) throw Error('Grade ' + grade + ', shift ' + shift + ' exceeds 4000 characters.');
    if (!text.trim()) return '';
    return text.split(',').map(token => {
      const parts = /^(\d{1,3})(?:\s*[-–]\s*(\d{1,3}))?$/.exec(token.trim());
      if (!parts || +parts[1] < 1 || +(parts[2] ?? parts[1]) < +parts[1] ||
          +(parts[2] ?? parts[1]) > +size)
        throw Error('Check grade ' + grade + ', shift ' + shift + '. Use ascending ranges within that grade’s count.');
      return parts.slice(1).filter(Boolean).join('-');
    }).join(',');
  }
  function encode(rows, shift) {
    if (!['A','B'].includes(shift) || rows.length !== 4) invalid();
    let runs = 0;
    let total = 0;
    const lines = rows.map((row,i) => {
      const size = row[0];
      if (!/^\d{1,3}$/.test(size)) invalid();
      total += Number(size);
      const data = normalize(row[shift === 'A' ? 1 : 2],size,tags[i],shift);
      if (data) runs += data.split(',').length;
      if (runs > 3996) throw Error('Use up to 3996 ranges per shift.');
      return tags[i] + '=' + Number(size) + ':' + data;
    });
    if (!total) throw Error('Enter at least one expected bag.');
    return ['KIT1 ' + shift, ...lines, ''].join('\n');
  }
  function decode(text) {
    if (typeof text !== 'string' || text.length > 17000) invalid();
    const lines = text.replaceAll('\r\n','\n').split('\n');
    if (lines.length !== 6 || lines[5] !== '' || !/^KIT1 [AB]$/.test(lines[0])) invalid();
    const rows = tags.map((tag,i) => {
      const match = /^([K123])=(\d{1,3}):([0-9,-]{0,4000})$/.exec(lines[i+1]);
      if (!match || match[1] !== tag) invalid();
      return [match[2], normalize(match[3],match[2],tag,lines[0].slice(-1))];
    });
    if (!rows.some(row => Number(row[0])) || rows.reduce((n, row) => n + (row[1] ? row[1].split(',').length : 0), 0) > 3996) invalid();
    return {shift:lines[0].slice(-1),rows};
  }
  function merge(files) {
    if (files.length !== 2) invalid();
    const [a,b] = files.map(decode).sort((l,r) => l.shift.localeCompare(r.shift));
    if (a.shift === b.shift) throw Error('Choose one file from A and one from B.');
    return a.rows.map(([size,marks],i) => {
      if (size !== b.rows[i][0]) throw Error('The two shifts disagree on the expected count for ' + tags[i] + '.');
      return [size,marks,b.rows[i][1]];
    });
  }
  root.KitShifts = {encode, merge, normalize};
  if (typeof module !== 'undefined' && module.exports) module.exports = root.KitShifts;
})(globalThis);
