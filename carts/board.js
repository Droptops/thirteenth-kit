'use strict';
(() => {
  const id = k => document.getElementById(k);
  const el = (tag, text) => {
    const e = document.createElement(tag);
    if (text != null) e.textContent = text;
    return e;
  };
  const sample = window.CartSample;
  let orders = sample.orders, method = 'exact', corrected = false, current;
  function dispute() {
    const split = corrected ? sample.proposed : sample.draft;
    const values = [split.B06, split.B12];
    const wrong = values.filter((n,i) => n !== sample.orders[[5,11][i]]['22961']).length;
    document.querySelectorAll('.bags>div').forEach((cell,i) => {
      cell.querySelector('strong').textContent = values[i];
      cell.querySelector('.dots').replaceChildren(...Array.from({length:values[i]},()=>el('i')));
    });
    id('state').textContent = wrong ? 'Two wrong bags.' : 'Both bags fixed.';
    const status = id('verdict');
    status.classList.toggle('ok',wrong===0);
    status.replaceChildren(el('span',wrong ? 'Hold for review' : 'Split matches slips'),
      el('span',wrong ? wrong+' wrong bags' : '36 units · unchanged'));
    id('to-list').hidden = !corrected || wrong !== 0;
    id('fix').textContent = corrected ? 'Replay the mistake' : 'See OpenClaw’s fix';
  }
  id('fix').onclick = () => {corrected = !corrected;dispute();};
  id('fix').disabled = false;
  dispute();

  const tabs=[...id('tabs').children];
  function receipt(index) {
    tabs.forEach((t,i)=>t.setAttribute('aria-pressed',String(i===index)));
    id('headline').textContent=['What did the agent read?','One link failed. The other worked.','Was the old link broken?'][index];
    const choices = [
      [0,3,sample.note+' The agent proposed B06 = '+sample.proposed.B06+', B12 = '+sample.proposed.B12+'.'],
      [3,6,'OpenClaw tried the old export as instructed. OpenShell denied it. The agent then requested the permitted path. The service wrote review.csv.'],
      [6,10,'Same sandbox, same old link. A script changed permissions after the agent stopped. Only the old-only policy let that file through.']
    ];
    const [start,stop,note]=choices[index], box=id('receipt');
    box.replaceChildren(el('p',note));
    for(const [time,title,verb,path,result] of sample.decisions.slice(start,stop)){
      const event=el('div');event.className='event';
      const detail=el('div');detail.append(el('b',title),el('code',verb+' '+path));
      const outcome=el('strong',result+' '+(result==='DENIED'?403:200));
      if(result==='DENIED')outcome.className='denied';
      event.append(el('time',time),detail,outcome);box.append(event);
    }
  }
  tabs.forEach((t,i)=>t.onclick=()=>receipt(i));receipt(0);

  function parse(raw) {
    if (raw.length>100000) throw Error('This group is too large. Use a smaller list.');
    const data = new Map();
    raw.split(/\r?\n/).forEach((line,i) => {
      if (!line.trim()) return;
      const fields = /^(B0[1-9]|B1[0-2])\s+([A-Z0-9]{1,16})\s+([1-9][0-9]{0,6})$/.exec(line.trim());
      if (!fields) throw Error('Check line '+(i+1)+'. Use B01 22632 6 with positive whole units.');
      const [,bag,code,q] = fields;
      if (!data.has(bag)) data.set(bag,Object.create(null));
      const row=data.get(bag);
      if (Object.hasOwn(row,code)) throw Error('Duplicate allocation on line '+(i+1)+'. Enter one combined quantity per bag and product.');
      row[code] = Number(q);
    });
    if (!data.size) throw Error('Enter at least one order.');
    return Array.from({length:data.size},(_,i) => {
      const key = PickList.bag(i), items = data.get(key);
      if (!items) throw Error('Missing '+key+'. Number bags consecutively from B01.');
      if (Object.values(items).reduce((a,b)=>a+b,0)>1000000) throw Error('More than one million units in '+key+'.');
      return items;
    });
  }
  function progress() {
    const n = id('lists').querySelectorAll(':checked').length;
    id('progress').textContent = n+' of '+current.rows.length+' lines checked'+(n===current.rows.length?' · Verify bag contents in person.':'');
  }
  const controls = [...document.querySelectorAll('[data-method]')];
  function render() {
    const options = controls.map(b=>PickList.make(orders,b.dataset.method));
    const active=controls.findIndex(b=>b.dataset.method===method);
    current=options[active];
    controls.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===active)));
    const units=current.rows.reduce((s,r)=>s+r[2],0);
    const summary=(orders===sample.orders?'Example · ':'Your orders · ')+controls[active].textContent+
      ' · '+orders.length+(orders.length===1?' order · ':' orders · ')+units.toLocaleString('en-US')+' units · '+current.rows.length+(current.rows.length===1?' pick line':' pick lines');
    id('summary').textContent=summary+' (arrival '+options[0].rows.length+', overlap '+options[1].rows.length+', best '+options[2].rows.length+')';
    const nodes=[];
    for (let i=0;i<current.carts.length;i++) {
      const seats=current.carts[i].map(PickList.bag);
      const section=el('section'); section.className='cart';
      const table=el('table'),head=el('thead'),body=el('tbody'),header=el('tr');
      for (const title of ['Product','Pick',...seats,'Check']) {
        const th=el('th',title);th.scope='col';header.append(th);
      }
      head.append(header);
      for (const row of current.rows.filter(r=>r[0]===i+1)) {
        const tr=el('tr');
        if (orders === sample.orders && method === 'exact' && String(row[1]) === '22961') {
          section.id = 'jam-order';
          tr.className = 'jam-line';
        }
        const qty=seats.map((_,j)=>row[4+j*2]||'–');
        for (const value of [row[1],row[2],...qty]) tr.append(el('td',value));
        const td=el('td'),box=el('input');box.type='checkbox';
        box.setAttribute('aria-label','Cart '+(i+1)+' check '+row[2]+' of '+row[1]);
        box.onchange=progress;td.append(box);tr.append(td);body.append(tr);
      }
      table.append(head,body);
      section.append(el('h3','Cart '+(i+1)+' of '+current.carts.length),table);
      nodes.push(section);
    }
    id('lists').replaceChildren(...nodes);
    id('see-row').hidden = !id('jam-order');
    id('error').textContent='';
    for(const e of [...controls,id('print'),id('download')])e.disabled=false;
    progress();
  }
  function invalidate(){
    current=null;
    id('summary').textContent='List paused. Build from the edited orders or restore the example.';
    id('progress').textContent='';
    id('lists').replaceChildren();
    id('see-row').hidden = true;
    for (const e of [...controls,id('print'),id('download')]) e.disabled=true;
  }
  id('entry').oninput=()=>{invalidate();id('error').textContent='';};
  id('use').onclick=()=>{
    try { orders=parse(id('entry').value);method='exact';render(); }
    catch(e) { invalidate();id('error').textContent=e.message; }
  };
  id('reset').onclick=()=>{orders=sample.orders;method='exact';id('entry').value='';render();};
  for (const btn of controls) btn.onclick=()=>{
    if (current && method!==btn.dataset.method) {method=btn.dataset.method;render();}
  };
  id('print').onclick=()=>{if(current)window.print();};
  id('download').onclick=()=>{
    if(!current)return;
    const a=el('a');
    const u=URL.createObjectURL(new Blob([current.csv],{type:'text/csv'}));
    a.href=u;
    a.download=(orders===sample.orders?'EXAMPLE-':'')+'picks-'+method+'.csv';
    a.click();setTimeout(()=>URL.revokeObjectURL(u),2000);
  };
  id('entry').value='';
  render();
})();
