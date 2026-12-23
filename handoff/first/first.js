"use strict";
(() => {
  const get = id => document.getElementById(id);
  const pairs = window.shiftCases;
  const picker = get("pair");
  for (const [i,c] of pairs.entries()) {
    picker.add(new Option("Pair "+c.number+" · "+c.kits+" kits · $"+c.total,i));
  }
  function text(parent, tag, content, cl) {
    const e = document.createElement(tag);
    e.textContent = content;
    if (cl) e.className=cl;
    parent.append(e);
  }
  function show() {
    const c=pairs[picker.selectedIndex];
    const kept=get("keep").getAttribute("aria-pressed")==="true";
    const r=kept ? c.kept : c.transfer;
    get("total").textContent=c.kits+" kits · $"+c.total;
    get("access").textContent=r.arrivals ? "Allowed" : "Denied · 403";
    get("arrivals").textContent=r.receipts+" receipt"+(r.receipts===1 ? "" : "s");
    get("buyer").textContent=r.first===r.off ? "Outgoing shift" : "Incoming shift";
    get("receipt").textContent=r.ref;
    get("outcome").classList.toggle("kept",kept);
    get("go").textContent="Pair "+c.number;
    get("compare").replaceChildren();
    for (const mode of ["kept","transfer"]) {
      const arm=c[mode], tile=document.createElement("section");
      tile.className="sheet "+mode;
      text(tile,"p",mode==="kept" ? "Both grants left open" : "Revoked, then granted","tag");
      text(tile,"h3","Shift "+arm.first+" ordered first");
      text(tile,"p",arm.off+" was off shift. "+arm.on+" was on duty.");
      text(tile,"code",arm.time+" UTC · "+arm.off+" / rev "+arm.rev+
           "\n"+(arm.arrivals ? "ALLOWED · reply lost (502)" : "DENIED · no arrival (403)"));
      text(tile,"p",arm.receipts+" receipt"+(arm.receipts===1?"":"s")+" before "+arm.on+" submitted.");
      text(tile,"p","Final receipt · "+arm.ref+" · $"+c.total);
      get("compare").append(tile);
    }
    get("raw").href="../../evidence/first/"+c.number+".json";
  }
  for (const id of ["keep","move"]) get(id).addEventListener("click",()=>{
    for (const b of ["keep","move"]) get(b).setAttribute("aria-pressed",String(b===id));
    show();
  });
  picker.addEventListener("change",show);
  show();
})();
