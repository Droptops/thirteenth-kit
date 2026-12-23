"use strict";
const get = id => document.getElementById(id);
const original = [...get("steps").children].map(li=>li.textContent);
function showReceipt(moved) {
  get("both").setAttribute("aria-pressed",String(!moved));
  get("move").setAttribute("aria-pressed",String(moved));
  get("receipt").classList.toggle("moved",moved);
  get("buyer").textContent = moved ? "B placed the order." : "A got there first.";
  get("port").textContent = moved ? "B · port 18768" : "A · port 18767";
  get("record").href = "../evidence/dispatch/" + (moved ? "d14155" : "d14154") + ".json";
  const items = moved ? [
    "The supervisor closed A’s route, checked both were closed, then enabled B.",
    "OpenShell denied A’s late order. Nothing reached the shop from A’s order link.",
    "B reserved 152 units. When the reply went missing, B read the receipt. One order."
  ] : original;
  get("steps").replaceChildren(...items.map(s=>{
    const li = document.createElement("li");
    li.textContent = s;
    return li;
  }));
}
get("both").onclick = ()=>showReceipt(false);
get("move").onclick = ()=>showReceipt(true);

const captions = document.querySelector("track");
function transcript() {
  const pane = get("transcript");
  const lines = Array.from(captions.track.cues || []).map(cue=>{
    const p = document.createElement("p");
    p.textContent = cue.text;
    return p;
  });
  pane.querySelector("div").replaceChildren(...lines);
  pane.hidden = !lines.length;
}
if (captions.readyState===2) transcript();
else captions.addEventListener("load",transcript,{once:true});
