(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./plan.js'));
  else root.PickList = factory(root.CartPlan);
})(typeof globalThis !== 'undefined' ? globalThis : this, function (plan) {
  'use strict';
  const bag = i => 'B' + String(i + 1).padStart(2, '0');
  const header = 'Cart,SKU,Pick,Bag1,Qty1,Bag2,Qty2,Bag3,Qty3,Bag4,Qty4';
  function make(orders, method) {
    const carts = plan.plan(orders,method);
    const rows = plan.lines(orders,carts).map(([cart,sku,total,...qs]) => {
      const seats = carts[cart-1];
      return [cart,sku,total,...qs.flatMap((qty,j) => [j<seats.length ? bag(seats[j]) : '',qty])];
    });
    const csv = [header,...rows.map(r=>r.join(','))].join('\n')+'\n';
    return {carts,rows,csv};
  }
  return {bag,header,make};
});
