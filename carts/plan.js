(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.CartPlan = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  function validate(orders) {
    if (!Array.isArray(orders) || orders.length < 1 || orders.length > 12) throw new TypeError('invalid orders');
    for (const order of orders) {
      if (!order || typeof order !== 'object' || Array.isArray(order) || (Object.getPrototypeOf(order) !== Object.prototype && Object.getPrototypeOf(order) !== null)) throw new TypeError('invalid order');
      const keys = Reflect.ownKeys(order);
      if (!keys.length) throw new TypeError('empty order');
      let total = 0;
      for (const key of keys) {
        if (typeof key !== 'string' || !/^[A-Z0-9]{1,16}$/.test(key) || !Object.prototype.propertyIsEnumerable.call(order, key) || !Number.isSafeInteger(order[key]) || order[key] <= 0) throw new TypeError('invalid item');
        total += order[key];
        if (total > 1000000) throw new TypeError('too many units');
      }
    }
  }
  function fifo(n) { const out = []; for (let i = 0; i < n; i += 4) out.push(Array.from({length: Math.min(4, n-i)}, (_, j) => i+j)); return out; }
  function exact(orders) {
    // Cache each possible four-order cart's cost and its movement for each slot.
    const costs = new Int32Array(4096), moves = Array.from({length: 3}, () => new Int8Array(4096));
    for (let a=0; a<9; a++) for (let b=a+1; b<10; b++) for (let c=b+1; c<11; c++) for (let d=c+1; d<12; d++) {
      const ids=[a,b,c,d], mask=(1<<a)|(1<<b)|(1<<c)|(1<<d), skus=new Set();
      for (const id of ids) for (const sku of Object.keys(orders[id])) skus.add(sku);
      costs[mask]=skus.size;
      for (let slot=0; slot<3; slot++) moves[slot][mask]=4-ids.filter(id => Math.floor(id/4)===slot).length;
    }
    let bestCost=Infinity, bestMoves=Infinity, best=null;
    function ids(mask) { const result=[]; for(let i=0;i<12;i++) if(mask & (1<<i)) result.push(i); return result; }
    function lexLess(a,b) { for(let i=0;i<12;i++) { if(a[i]!==b[i]) return a[i]<b[i]; } return false; }
    // Enumerating ordered cart masks also considers all cart labels for movement tie-breaking.
    const masks=[]; for(let m=0;m<4096;m++) if(costs[m]) masks.push(m);
    for (const a of masks) for (const b of masks) {
      if (a & b) continue;
      const c=4095 ^ a ^ b;
      const cost=costs[a]+costs[b]+costs[c];
      if(cost>bestCost) continue;
      const moved=moves[0][a]+moves[1][b]+moves[2][c];
      if(cost===bestCost && moved>bestMoves) continue;
      const candidate=ids(a).concat(ids(b),ids(c));
      if(cost<bestCost || moved<bestMoves || !best || lexLess(candidate,best)) { bestCost=cost; bestMoves=moved; best=candidate; }
    }
    return [best.slice(0,4),best.slice(4,8),best.slice(8,12)];
  }
  function plan(orders, method) {
    validate(orders);
    if (!['fifo','greedy','exact'].includes(method)) throw new TypeError('invalid method');
    if (orders.length < 12 || method === 'fifo') return fifo(orders.length);
    if (method === 'exact') return exact(orders);
    const remaining=Array.from({length:orders.length},(_,i)=>i), carts=[];
    while(remaining.length) {
      const cart=[remaining.shift()], seen=new Set(Object.keys(orders[cart[0]]));
      while(cart.length<4 && remaining.length) {
        let best=0, bestScore=-1;
        for(let j=0;j<remaining.length;j++) { let score=0; for(const sku of Object.keys(orders[remaining[j]])) if(seen.has(sku)) score++; if(score>bestScore) { bestScore=score; best=j; } }
        const id=remaining.splice(best,1)[0]; cart.push(id); for(const sku of Object.keys(orders[id])) seen.add(sku);
      }
      carts.push(cart);
    }
    return carts;
  }
  function lines(orders,carts) {
    validate(orders);
    const expected=fifo(orders.length);
    if(!Array.isArray(carts) || carts.length!==expected.length) throw new TypeError('invalid carts');
    const seen=new Set(), result=[];
    carts.forEach((cart,i)=> {
      if(!Array.isArray(cart) || cart.length!==expected[i].length) throw new TypeError('invalid cart width');
      const items=new Map();
      cart.forEach((id,slot)=> {
        if(!Number.isInteger(id) || id<0 || id>=orders.length || seen.has(id)) throw new TypeError('invalid index');
        seen.add(id);
        for(const [sku,qty] of Object.entries(orders[id])) { if(!items.has(sku)) items.set(sku,[0,0,0,0]); items.get(sku)[slot]=qty; }
      });
      for(const sku of [...items.keys()].sort()) { const q=items.get(sku); result.push([i+1,sku,q.reduce((a,b)=>a+b,0),...q]); }
    });
    if(seen.size!==orders.length) throw new TypeError('missing index');
    return result;
  }
  return {plan,lines};
});
