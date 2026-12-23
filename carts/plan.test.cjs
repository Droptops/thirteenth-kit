'use strict';
const assert = require('node:assert/strict');
const {plan,lines} = require('./plan.js');
const fifo = n => Array.from({length:Math.ceil(n/4)},(_,i)=>Array.from({length:Math.min(4,n-4*i)},(_,j)=>4*i+j));
function score(orders,carts) { return carts.reduce((n,c)=>n+new Set(c.flatMap(i=>Object.keys(orders[i]))).size,0); }
// Independent recursive enumeration of unlabeled partitions, then label permutations.
function brute(orders) {
  let best;
  function consider(groups) {
    for(const p of [[0,1,2],[0,2,1],[1,0,2],[1,2,0],[2,0,1],[2,1,0]]) {
      const carts=p.map(i=>groups[i]), flat=carts.flat(), cost=score(orders,carts), moved=flat.filter((id,i)=>Math.floor(id/4)!==Math.floor(i/4)).length;
      const key=[cost,moved,...flat];
      if(!best || key.some((v,i)=>v<best[i] && key.slice(0,i).every((x,j)=>x===best[j]))) best=key;
    }
  }
  function rec(left, groups) {
    if(!left.length) { consider(groups); return; }
    if(left.length===4) { consider([...groups,left]); return; }
    for(let a=1;a<left.length-2;a++) for(let b=a+1;b<left.length-1;b++) for(let c=b+1;c<left.length;c++) {
      const chosen=[left[0],left[a],left[b],left[c]], set=new Set(chosen);
      rec(left.filter(x=>!set.has(x)),[...groups,chosen]);
    }
  }
  rec(Array.from({length:12},(_,i)=>i),[]); return best;
}
let seed=12345; function rand(n) { seed=(Math.imul(seed,1664525)+1013904223)>>>0; return seed%n; }
for(let n=1;n<12;n++) for(const method of ['fifo','greedy','exact']) assert.deepEqual(plan(Array.from({length:n},()=>({A:1})),method),fifo(n));
for(let trial=0;trial<5;trial++) {
  const orders=Array.from({length:12},()=> { const o={}; for(let j=0;j<4;j++) o['S'+rand(13)]=1+rand(5); return o; });
  const actual=plan(orders,'exact'), flat=actual.flat();
  assert.deepEqual([score(orders,actual),flat.filter((id,i)=>Math.floor(id/4)!==Math.floor(i/4)).length,...flat],brute(orders));
}
assert.deepEqual(plan(Array.from({length:12},()=>({A:1})),'exact'),fifo(12));
const g=Array.from({length:12},(_,i)=>({['S'+i]:1})); g[0]={A:1}; g[5]={A:1}; g[7]={A:1};
assert.deepEqual(plan(g,'greedy')[0],[0,5,7,1]);
assert.deepEqual(lines([{B:2,A:1},{A:3},{C:2},{A:4},{D:1}],[[1,0,2,3],[4]]),[[1,'A',8,3,1,0,4],[1,'B',2,0,2,0,0],[1,'C',2,0,0,2,0],[2,'D',1,1,0,0,0]]);
for(const bad of [[],[{}],[{a:1}],[{A:0}],[{A:1.1}],[{A:1000001}],[{A:1,B:1000000}],new Array(13).fill({A:1}),[[]]]) assert.throws(()=>plan(bad,'fifo'));
assert.throws(()=>plan([{A:1}],'other'));
for(const carts of [[[0,1],[2,3,4]],[[0,1,2,2],[4]],[[0,1,2,5],[4]],[[0,1,2,3]],[[0,1,2,3],[4,4]]]) assert.throws(()=>lines(new Array(5).fill({A:1}),carts));
console.log('All planner tests passed');
