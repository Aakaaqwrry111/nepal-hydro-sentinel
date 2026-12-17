/* ---------- usability layer: quick start, plain-English status, plant search, shortcuts ---------- */
const LVWORD = {LOW:"low",MODERATE:"moderate",HIGH:"high",CRITICAL:"critical"};
const WHEN = {flood_nowcast:"in the next 1 to 6 hours", landslide_72h:"in the next 1 to 3 days"};

/* plain-English status banner on the map */
function renderBrief(){
  const box=$("#brief"); if(!box) return;
  const ids=ranked("overall"), top=ids[0], ts=overall(top), tl=lvl(ts);
  const crit=D.plants.filter(p=>overall(p.id)>=.75).length, high=D.plants.filter(p=>{ const s=overall(p.id); return s>=.5&&s<.75; }).length;
  const when = state.mode==="timeline" ? "At this point in the timeline" : isLive() ? "Right now" : "On 27 Sep 2024";
  let msg;
  if(!crit && !high) msg=`${when}, all ${D.plants.length} plants are at low or moderate risk. Nothing needs action.`;
  else msg=`${when}, ${crit?crit+" plant"+(crit>1?"s are":" is")+" critical":""}${crit&&high?" and ":""}${high?high+" "+(high>1?"are":"is")+" high":""}. Most urgent: ${PL[top].name} (${pct(ts)}).`;
  box.replaceChildren(...[
    h("i",{class:"dotl",style:`background:${COLORS[tl]}`}),
    h("span",{class:"bt",text:msg}),
    (crit||high)?h("button",{class:"btn gold",type:"button",onclick:()=>openPlant(top)},"Show me"):null].filter(Boolean));
}

/* plain-English summary at the top of the plant panel */
function plainSummary(id){
  const dbody=drawer.querySelector(".dbody"); if(!dbody) return;
  let box=$("#dPlain"); if(!box){ box=h("div",{class:"plain",id:"dPlain"}); dbody.prepend(box); }
  const f=score(id,"flood_nowcast"), l=score(id,"landslide_72h");
  const hz=l>f?"landslide_72h":"flood_nowcast", x=Math.max(f,l), lv=lvl(x);
  const acts=actionsFor(id,sh(id));
  const what=hz==="landslide_72h"?"landslide":"flooding";
  box.style.setProperty("--c",COLORS[lv]);
  box.replaceChildren(...[
    h("div",{class:"pk",text:"In plain words"}),
    h("p",{},h("b",{text:`${LVWORD[lv][0].toUpperCase()+LVWORD[lv].slice(1)} chance of ${what} ${WHEN[hz]}`}),` (${pct(x)}).`),
    acts.length?h("p",{class:"do"},h("b",{text:"Do now: "}),acts[0].title+"."):h("p",{class:"do",text:"No action needed. Keep routine monitoring."}),
    state.mode!=="timeline"&&!isDef(state.shocks[id])?h("p",{class:"scnw",text:"You're looking at a simulated scenario, not real conditions."}):null].filter(Boolean));
}
const _updateDrawer=updateDrawer;
updateDrawer=function(){ _updateDrawer(); if(state.sel) plainSummary(state.sel); };
const _tlDrawerUpdate=tlDrawerUpdate;
tlDrawerUpdate=function(){ _tlDrawerUpdate(); if(state.sel) plainSummary(state.sel); };
const _renderScn=renderScn;
renderScn=function(){ _renderScn(); renderBrief(); };

/* plant search */
(function(){
  const inp=$("#plantSearch"), dl=$("#plantList"); if(!inp) return;
  D.plants.slice().sort((a,b)=>a.name.localeCompare(b.name)).forEach(p=>dl.append(h("option",{value:p.name},`${p.capacity_mw} MW \u00b7 ${p.river}`)));
  const go=()=>{ const q=inp.value.trim().toLowerCase(); if(!q) return;
    const p=D.plants.find(p=>p.name.toLowerCase()===q)||D.plants.find(p=>p.name.toLowerCase().includes(q)||p.river.toLowerCase().includes(q));
    if(p){ openPlant(p.id); inp.value=""; inp.blur(); } else { inp.classList.add("bad"); setTimeout(()=>inp.classList.remove("bad"),900); } };
  inp.addEventListener("change",go);
  inp.addEventListener("keydown",e=>{ if(e.key==="Enter"){ e.preventDefault(); go(); } });
})();

/* quick start guide */
function openGuide(){
  const step=(n,title,text,label,fn)=>h("div",{class:"gstep"},h("span",{class:"gn",text:n}),h("div",{},h("b",{text:title}),h("p",{text}),
    h("button",{class:"btn",type:"button",onclick:()=>{ $("#modalRoot").replaceChildren(); fn(); }},label)));
  const top=ranked("overall")[0];
  modal(h("div",{class:"guide"},
    h("h2",{text:"Welcome to Nepal Hydro Sentinel"}),
    h("p",{class:"small",style:"margin-top:4px",text:"It warns 15 hydropower plants about floods (next 1 to 6 hours) and landslides (next 1 to 3 days). Each dot is a plant: colour shows risk, size shows capacity."}),
    h("div",{class:"lgd"},LV.slice().reverse().map(k=>h("span",{},h("i",{class:"sw",style:`background:${COLORS[k]}`}),LVWORD[k]))),
    step("1","See the riskiest plant","Opens its risk, the reasons behind it and what to do.","Open "+PL[top].name,()=>openPlant(top)),
    step("2","Try a what-if","Drag the rain or river sliders and watch every score change.","Open the simulator",()=>{ if(state.mode==="timeline") setMode("replay"); openPlant(top); setTimeout(()=>{ const s=$("#s_rain"); if(s) s.closest(".sec").scrollIntoView({behavior:"smooth",block:"start"}); },500); }),
    step("3","Replay a real disaster","Watch the July 2025 Bhotekoshi flood hour by hour.","Play the 2025 flood",()=>setMode("timeline")),
    step("4","Ask in plain English","Type questions like \u201cWhich plants are most at risk?\u201d","Open Ask Sentinel",()=>{ setTab("ask"); setTimeout(()=>$("#q").focus(),50); }),
    h("p",{class:"small",style:"margin:12px 0 0",text:"Shortcuts: / search a plant \u00b7 Esc close \u00b7 ? this guide"})));
}
$("#helpBtn").addEventListener("click",openGuide);
document.addEventListener("keydown",e=>{
  const typing=/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName||"");
  if(typing) return;
  if(e.key==="/"){ e.preventDefault(); $("#plantSearch")?.focus(); }
  else if(e.key==="?"){ e.preventDefault(); openGuide(); }
});

/* marker tooltip hint */
const _tipFor=tipFor;
tipFor=function(p){ const t=_tipFor(p); t.append(h("div",{class:"tthint",text:"Click for details"})); return t; };

const _openPlant=openPlant, _closeDrawer=closeDrawer;
openPlant=function(id){ _openPlant(id); document.body.classList.toggle("psel",!!state.sel); };
closeDrawer=function(){ _closeDrawer(); document.body.classList.remove("psel"); };

renderBrief();
if(!/[?&](mode=live|noguide)/.test(location.search)) setTimeout(openGuide,600);
