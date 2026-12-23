"use strict";
const byId = id => document.getElementById(id);
let start, events = [];
const pad = i => String(i).padStart(2,"0");
function jars() {
  for(const k of ["left","right"]){
    const label = byId(k);
    label.nextElementSibling.replaceChildren(...Array.from({length:Number(label.textContent)},()=>document.createElement("i")));
  }
}
jars();
const showEvent = e => {
  const card = byId("activity");
  card.className = e.kind;
  const h = document.createElement("h2");
  h.textContent = e.title;
  const p = document.createElement("p");
  p.textContent = e.detail.replace("1 verified lists","1 verified list");
  card.replaceChildren(h,p);
  if(e.title==="Split checked"){
    const m = e.detail.match(/B06 gets (\d+).*B12 gets (\d+)/);
    if(m) {
      byId("left").textContent = m[1]; byId("right").textContent = m[2]; jars();
      byId("status").textContent = "OpenClaw split · verified";
      document.body.classList.add("done");
    }
  }
  if(e.kind==="denied" && e.title.includes("OpenShell")) {
    byId("version").textContent = e.detail.replace("HTTP:POST [MED] ","");
  }
  if(e.detail.includes("Loaded")) byId("version").textContent = "OpenShell · "+e.detail;
  const entries = events.slice(-4).reverse().map(d=>{
    const row = document.createElement("div");
    const at = document.createElement("time"), b = document.createElement("b");
    at.textContent = d.at.slice(11,19)+" UTC"; b.textContent=d.title;
    row.className=d.kind; row.append(at,b); return row;
  });
  byId("tape").replaceChildren(...entries);
  events.push(e);
  if(e.title==="Handoff complete"||e.kind==="stop"){
    byId("live").textContent=e.kind==="stop"?"STOPPED":"CLOSED";
    clearInterval(start);
  }
};
function armDesk(name) {
  const button = byId("go");
  byId("session").textContent = "LAB   /   "+name;
  byId("live").textContent="READY";
  button.disabled=false;
  button.onclick=()=>{
    button.disabled=true;
    const t=Date.now();
    byId("live").textContent="● LIVE";
    button.textContent="Starting the shop…";
    start=setInterval(()=>{
      const dt=Math.floor((Date.now()-t)/1000);
      byId("clock").textContent=pad(Math.floor(dt/60))+":"+pad(dt%60);
    },250);
    document.body.dataset.requested="yes";
  };
}
