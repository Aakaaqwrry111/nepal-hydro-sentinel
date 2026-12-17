/* ---------- timeline: hour-by-hour, out-of-sample playback of a real event ----------
   Data: frontend/mockup/timeline.json from ml/export_timeline.py. Scores come from leave-one-year-out
   predictions, so the models that scored this year never saw it. Event facts are quoted from news reports.
   In timeline mode score() reads the recorded scores; what-if sliders are off (they need live features). */
const TLD = __TIMELINE__;
const TLS = {i:0, playing:false, timer:null, speed:4, levels:null, shown:new Set(), pauseAt:true};
const tlT = i => new Date(Date.parse(TLD.t0)+i*3600e3);
const tlShort = i => tlT(i).toLocaleString("en-GB",{timeZone:"Asia/Kathmandu",day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",hour12:false});
const tlDay = i => tlT(i).toLocaleString("en-GB",{timeZone:"Asia/Kathmandu",day:"numeric",month:"short"});
const tlHourNpt = i => +tlT(i).toLocaleString("en-GB",{timeZone:"Asia/Kathmandu",hour:"2-digit",hour12:false});
const MOMENTS = TLD.event.moments.map(m=>({...m, i:Math.min(TLD.n-1,Math.ceil((Date.parse(m.t)-Date.parse(TLD.t0))/3600e3))}));
const isTL = () => state.mode==="timeline";
const mTime = m => new Date(m.t).toLocaleString("en-GB",{timeZone:"Asia/Kathmandu",day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",hour12:false});

function tlVal(pid,key,i=TLS.i){
  const a=TLD.plants[pid]?.[key]; if(!a) return 0;
  for(let k=i;k>=0;k--) if(a[k]!=null) return a[k];
  return 0;
}
function tlScore(pid,hz){ return tlVal(pid,hz==="flood_nowcast"?"f":"l"); }
const tlOverall = (pid,i=TLS.i) => Math.max(tlVal(pid,"f",i),tlVal(pid,"l",i));
const tlLevels = i => Object.fromEntries(D.plants.map(p=>[p.id,lvl(tlOverall(p.id,i))]));
function stamp(){ return isTL() ? tlShort(TLS.i)+" NPT" : clock(); }
function scanLabel(){
  if(isTL()) return "timeline, "+tlShort(TLS.i)+" NPT";
  return (isLive()?"live, latest hour ":"replay ")+npt(D.replay_as_of)+" NPT";
}
function alertTextAt(pid,i){ const keep=TLS.i; TLS.i=i; const t=alertText(pid); TLS.i=keep; return t; }
function tlWhy(id,hz){
  const r=fmt(tlVal(id,"r24")), qr=tlVal(id,"qr").toFixed(2), idr=tlVal(id,"idr").toFixed(2);
  return hz==="flood_nowcast" ? `river at ${qr}\u00d7 its 95th percentile, ${r} mm rain in 24 h` : `rain at ${idr}\u00d7 the Nepal landslide threshold, ${r} mm in 24 h`;
}

/* ----- bar ----- */
const tlbar=$("#tlbar"), tlRange=$("#tlRange"), tlCard=$("#tlEvent");
function tlBuildBar(){
  $("#tlTitle").textContent=TLD.event.title;
  tlRange.max=TLD.n-1;
  const W=1000,H=44, X=i=>i/(TLD.n-1)*W, Y=v=>H-v*H;
  const mx=[...Array(TLD.n).keys()].map(i=>Math.max(...D.plants.map(p=>tlOverall(p.id,i))));
  const svg=$("#tlSpark"); svg.setAttribute("viewBox",`0 0 ${W} ${H}`); svg.setAttribute("preserveAspectRatio","none"); svg.replaceChildren();
  const defs=sv("defs",{},sv("linearGradient",{id:"tlg",x1:0,x2:0,y1:0,y2:1},sv("stop",{offset:"0%","stop-color":"#dc2626","stop-opacity":.75}),sv("stop",{offset:"50%","stop-color":"#f97316","stop-opacity":.45}),sv("stop",{offset:"100%","stop-color":"#16a34a","stop-opacity":.15})));
  svg.append(defs,
    sv("path",{d:`M0,${H} `+mx.map((v,i)=>`L${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join(" ")+` L${W},${H} Z`,fill:"url(#tlg)"}),
    sv("line",{x1:0,x2:W,y1:Y(.5),y2:Y(.5),stroke:"rgba(249,115,22,.6)","stroke-dasharray":"4 4","stroke-width":1,"vector-effect":"non-scaling-stroke"}));
  MOMENTS.forEach(m=>svg.append(sv("line",{x1:X(m.i),x2:X(m.i),y1:0,y2:H,stroke:"#ef4444","stroke-width":2,"vector-effect":"non-scaling-stroke"})));
  svg.append(sv("line",{id:"tlCursor",x1:0,x2:0,y1:0,y2:H,stroke:"#ebcb8f","stroke-width":2,"vector-effect":"non-scaling-stroke"}));
  const ax=$("#tlAxis"); ax.replaceChildren();
  for(let i=0;i<TLD.n;i++) if(tlHourNpt(i)===0 && tlT(i).getUTCDate()%2===0) ax.append(h("span",{style:`left:${i/(TLD.n-1)*100}%`,text:tlDay(i)}));
  const mk=$("#tlMarks"); mk.replaceChildren();
  MOMENTS.forEach(m=>mk.append(h("button",{type:"button",class:"tlmk",style:`left:${m.i/(TLD.n-1)*100}%`,title:`${mTime(m)} NPT: ${m.title}`,onclick:()=>{ tlPause(); tlStep(Math.max(0,m.i-1),false); TLS.shown.delete(m.i); tlStep(m.i,true); }},"!")));
}
function tlRender(){
  refreshMap();
  $("#tlTime").textContent=tlShort(TLS.i)+" NPT";
  tlRange.value=TLS.i;
  const c=$("#tlCursor"); if(c){ const x=TLS.i/(TLD.n-1)*1000; c.setAttribute("x1",x); c.setAttribute("x2",x); }
  modeChip();
  if(state.sel) tlDrawerUpdate();
}

/* ----- agents during playback ----- */
function tlAgents(from,to){ for(let k=from+1;k<=to;k++) tlAgentsAt(k); }
function tlAgentsAt(i){
  const now=tlLevels(i), prev=TLS.levels||now; TLS.levels=now;
  const ch=Object.keys(now).filter(pid=>now[pid]!==prev[pid] && (LV.indexOf(now[pid])>=2||LV.indexOf(prev[pid])>=2));
  ch.forEach(pid=>{
    const up=LV.indexOf(now[pid])>LV.indexOf(prev[pid]), hz=tlScore(pid,"flood_nowcast")>=tlScore(pid,"landslide_72h")?"flood_nowcast":"landslide_72h";
    log("watch",`[${tlShort(i)}] ${link(pid)}: ${prev[pid]} \u2192 **${now[pid]}** (${HZ[hz].name.toLowerCase()} ${pct(tlScore(pid,hz))}).`,up?"up":"down");
    if(up && LV.indexOf(now[pid])>=2){
      log("analyst",`[${tlShort(i)}] ${link(pid)}: ${tlWhy(pid,hz)}.`);
      const ds=downstreamOf(pid); if(ds.length) log("cascade",`${link(pid)} is upstream of ${ds.map(x=>`${link(x)} (${km(PL[pid],PL[x])} km)`).join(", ")}.`,"up");
      const q=A.queue.get(pid);
      if(!q){ A.queue.set(pid,{id:pid,level:now[pid],status:"pending",at:tlShort(i)+" NPT",scn:false,frozen:alertTextAt(pid,i)}); log("dispatch",`[${tlShort(i)}] Drafted an alert for ${link(pid)}. In real use it would go out now.`); }
      else if(LV.indexOf(now[pid])>LV.indexOf(q.level)){ Object.assign(q,{level:now[pid],status:"pending",at:tlShort(i)+" NPT",esc:true,frozen:alertTextAt(pid,i)}); log("dispatch",`[${tlShort(i)}] Escalated the alert for ${link(pid)} to ${now[pid]}.`,"up"); }
    }
  });
  if(ch.length){ renderQueue(); const hot=Object.values(now).filter(l=>LV.indexOf(l)>=2).length; agStatus("watch","done",`${hot} plants HIGH+ at ${tlShort(i)}`); }
}
function tlMoment(m){
  TLS.shown.add(m.i);
  if(TLS.pauseAt) tlPause();
  const f=tlScore(m.plant,"flood_nowcast"), l=tlScore(m.plant,"landslide_72h");
  log("sys",`**${mTime(m)} NPT. ${m.title}.** ${m.detail} (${m.source})`,"warn");
  log("watch",`${link(m.plant)} at this hour: flood ${pct(f)} ${lvl(f)}, landslide ${pct(l)} ${lvl(l)}. ${tlWhy(m.plant,"flood_nowcast")}.`);
  if(m===MOMENTS[0]){
    log("analyst","No rain signal upstream, so the rain-driven models stay LOW. A GLOF isn't caused by rain: this is the models' blind spot.","warn");
    const ds=downstreamOf(m.plant);
    if(ds.length) log("cascade",`${link(m.plant)} sits upstream of ${ds.map(x=>`${link(x)} (${km(PL[m.plant],PL[x])} km straight-line, model ${lvl(tlOverall(x))})`).join(", ")}. An upstream GLOF sensor is what would warn them.`,"up");
    const chain=[m.plant,...ds].filter(x=>A.queue.has(x));
    log("dispatch",chain.length?`Alerts already drafted on this river: ${chain.map(link).join(", ")}.`:"No alert drafted for this river: no score crossed HIGH before the flood.",chain.length?"":"warn");
  }
  tlShowCard(m);
  map.flyTo([PL[m.plant].lat,PL[m.plant].lon],9,{duration:1.2});
}
function tlShowCard(m){
  tlCard.replaceChildren();
  const body = m
    ? [h("div",{class:"tle-k",text:`${mTime(m)} NPT \u00b7 ${PL[m.plant].name}`}),h("b",{text:m.title}),h("p",{text:m.detail}),
       h("p",{class:"tle-m"},`Sentinel at this hour: `,h("b",{text:`${pct(tlOverall(m.plant,m.i))} ${lvl(tlOverall(m.plant,m.i))}`}),". The rain models can't see a glacial lake outburst."),
       h("div",{class:"tle-s",text:"Source: "+m.source})]
    : [h("div",{class:"tle-k",text:`${tlShort(0)} to ${tlShort(TLD.n-1)} NPT`}),h("b",{text:TLD.event.title}),h("p",{text:TLD.event.summary}),
       h("p",{class:"tle-m",text:"Press play. The map shows each hour as the models scored it. "+TLD.note}),
       h("div",{class:"tle-s"},"Sources: ",TLD.event.sources.map((s,k)=>[k?", ":"",h("a",{href:s.url,target:"_blank",rel:"noopener",text:s.name})]))];
  tlCard.append(h("button",{class:"x",type:"button","aria-label":"Close",onclick:()=>{tlCard.hidden=true;}},"\u00d7"),...body);
  tlCard.classList.toggle("ev",!!m); tlCard.hidden=false;
}

/* ----- playback ----- */
function tlStep(n,fromPlay){
  n=Math.max(0,Math.min(TLD.n-1,n));
  const prev=TLS.i; TLS.i=n;
  if(fromPlay){
    tlAgents(prev,n);
    const m=MOMENTS.find(m=>m.i>prev && m.i<=n && !TLS.shown.has(m.i));
    tlRender();
    if(m) tlMoment(m);
  } else { TLS.levels=tlLevels(n); tlRender(); }
}
function tlPlay(){
  if(TLS.playing) return;
  if(TLS.i>=TLD.n-1){ TLS.i=0; TLS.shown.clear(); TLS.levels=tlLevels(0); A.gen++; A.queue.clear(); renderQueue(); }
  TLS.playing=true; $("#tlPlay").textContent="\u275a\u275a"; $("#tlPlay").setAttribute("aria-label","Pause");
  if(TLS.i===0) log("sys",`Playing ${TLD.event.title}: ${tlShort(0)} to ${tlShort(TLD.n-1)} NPT.`);
  TLS.timer=setInterval(()=>{
    let n=Math.min(TLD.n-1,TLS.i+TLS.speed);
    const m=MOMENTS.find(m=>m.i>TLS.i && m.i<=n && !TLS.shown.has(m.i)); if(m) n=m.i;
    tlStep(n,true);
    if(TLS.i>=TLD.n-1){ tlPause(); log("sys","Timeline finished. Drag the slider to revisit any hour."); }
  },160);
}
function tlPause(){ TLS.playing=false; clearInterval(TLS.timer); TLS.timer=null; $("#tlPlay").textContent="\u25b6"; $("#tlPlay").setAttribute("aria-label","Play"); }
$("#tlPlay").addEventListener("click",()=>TLS.playing?tlPause():tlPlay());
tlRange.addEventListener("input",()=>{ tlPause(); tlStep(+tlRange.value,false); });
document.querySelectorAll(".tlspeed button").forEach(b=>b.addEventListener("click",()=>{ TLS.speed=+b.dataset.sp; document.querySelectorAll(".tlspeed button").forEach(x=>x.setAttribute("aria-pressed",String(x===b))); }));
$("#tlPauseAt").addEventListener("change",e=>{ TLS.pauseAt=e.target.checked; });
$("#tlClose").addEventListener("click",()=>setMode("replay"));

/* ----- enter / exit ----- */
function tlEnter(){
  if(state.sel) closeDrawer();
  state.mode="timeline"; state.shocks={}; document.body.dataset.mode="timeline";
  TLS.i=0; TLS.shown=new Set(); TLS.levels=tlLevels(0);
  A.prev=null; A.gen++; A.queue.clear(); renderQueue();
  tlbar.hidden=false; tlBuildBar(); tlRender(); tlShowCard(null);
  map.flyToBounds(NEPAL_B,{padding:[10,10],duration:.8});
  log("sys",`Timeline loaded: ${TLD.event.title}, ${tlShort(0)} to ${tlShort(TLD.n-1)} NPT. ${TLD.note}`);
  runAgents("timeline start");
}
function tlExit(){
  tlPause(); tlbar.hidden=true; tlCard.hidden=true; document.body.dataset.mode="";
  applyData(REPLAY_DATA,"replay");
  log("sys","Timeline closed. Back to the 27 Sep 2024 replay.");
  runAgents("timeline closed");
}

/* ----- plant panel in timeline mode ----- */
function tlDrawer(id){
  const p=PL[id]; drawer.replaceChildren();
  const onChain=downstreamOf(id).length||upstreamOf(id).length;
  drawer.append(
    h("div",{class:"dhead"},h("div",{},h("h2",{text:p.name}),h("div",{class:"sub",text:`${p.capacity_mw} MW \u00b7 ${p.river} \u00b7 ${p.district}`}),
      h("div",{class:"tags"},h("span",{class:"tag",text:"Timeline: out-of-sample scores"}),p.glof_exposed?h("span",{class:"tag warn",text:"GLOF-exposed"}):null)),
      h("button",{class:"x",type:"button","aria-label":"Close panel",onclick:()=>closeDrawer()},"\u00d7")),
    h("div",{class:"dbody"},
      h("div",{class:"sec"},h("h4",{id:"tdAt"}),h("div",{class:"risks",id:"tdRisk"})),
      h("div",{class:"sec"},h("h4",{text:"Conditions at this hour"}),h("div",{class:"conds",id:"tdConds"})),
      h("div",{class:"sec"},h("h4",{text:"21 days, hour by hour"}),h("div",{id:"tdChart"})),
      (id===MOMENTS[0]?.plant||onChain)?h("div",{class:"callout"},h("b",{text:"Why the scores stay low here. "}),TLD.event.summary+" Rain-driven models can't see that coming; an upstream lake or gauge alarm can."):null,
      h("p",{class:"draft",text:"What-if sliders are off in the timeline: they need the full feature set for each hour. Switch to Replay or Live to simulate."})));
  tlDrawerUpdate();
}
function tlDrawerUpdate(){
  const id=state.sel; if(!id||!$("#tdRisk")) return;
  $("#tdAt").textContent="Risk at "+tlShort(TLS.i)+" NPT";
  const rc=$("#tdRisk"); rc.replaceChildren();
  for(const hz of ["flood_nowcast","landslide_72h"]){ const x=tlScore(id,hz), lv=lvl(x);
    rc.append(h("div",{class:"rc"},h("div",{class:"hz"},HZ[hz].long,h("small",{text:"horizon "+HZ[hz].horizon})),
      h("div",{class:"big",style:`color:${COLORS[lv]}`},pct(x),h("span",{class:`pill ${lv}`,text:lv})),
      h("div",{class:"bar"},h("i",{style:`left:${x*100}%`})))); }
  const cd=$("#tdConds"); cd.replaceChildren();
  [[fmt(tlVal(id,"r24")),"mm rain, 24 h"],[fmt(tlVal(id,"q")),"m\u00b3/s discharge"],[tlVal(id,"qr").toFixed(2)+"\u00d7","of plant's p95 flow"],[tlVal(id,"idr").toFixed(2)+"\u00d7","landslide rain threshold"]]
    .forEach(([a,b])=>cd.append(h("div",{},h("b",{text:a}),h("span",{text:b}))));
  $("#tdChart").replaceChildren(tlChart(id));
}
function tlChart(id){
  const W=420,H=150,L0=26,R0=6,T=8,B=20,n=TLD.n, X=i=>L0+i/(n-1)*(W-L0-R0), Y=v=>T+(1-v)*(H-T-B);
  const svg=sv("svg",{class:"chart",viewBox:`0 0 ${W} ${H}`,role:"img","aria-label":"Flood and landslide scores over 21 days"});
  const r=TLD.plants[id].r24.map(v=>v||0), mr=Math.max(...r,1);
  r.forEach((v,i)=>{ if(i%3) return; const hh=v/mr*(H-T-B)*.35; svg.append(sv("rect",{x:X(i),y:H-B-hh,width:Math.max((W-L0-R0)/n*3-.5,.5),height:hh,fill:"#3b82f6",opacity:.35})); });
  svg.append(sv("line",{x1:L0,x2:W-R0,y1:Y(.5),y2:Y(.5),stroke:"rgba(249,115,22,.55)","stroke-dasharray":"3 3"}),
    sv("line",{x1:L0,x2:W-R0,y1:Y(0),y2:Y(0),stroke:"#2b3850"}));
  const line=(k,c)=>sv("polyline",{points:TLD.plants[id][k].map((v,i)=>`${X(i).toFixed(1)},${Y(v??0).toFixed(1)}`).join(" "),fill:"none",stroke:c,"stroke-width":1.5});
  svg.append(line("f","#60a5fa"),line("l","#c084fc"));
  MOMENTS.forEach(m=>svg.append(sv("line",{x1:X(m.i),x2:X(m.i),y1:T,y2:H-B,stroke:"#ef4444","stroke-dasharray":"2 2"})));
  svg.append(sv("line",{x1:X(TLS.i),x2:X(TLS.i),y1:T,y2:H-B,stroke:"#ebcb8f","stroke-width":1.5}));
  svg.append(sv("text",{x:2,y:Y(1)+8},"100%"),sv("text",{x:2,y:Y(.5)+3},"50%"),sv("text",{x:2,y:Y(0)},"0%"));
  for(let i=0;i<n;i++) if(tlHourNpt(i)===0 && tlT(i).getUTCDate()%4===0) svg.append(sv("text",{x:X(i),y:H-5,"text-anchor":"middle"},tlDay(i)));
  return h("div",{},svg,h("div",{class:"small",style:"display:flex;gap:12px;margin-top:2px;flex-wrap:wrap"},
    h("span",{},h("b",{style:"color:#60a5fa",text:"\u2500 "}),"flood"),h("span",{},h("b",{style:"color:#c084fc",text:"\u2500 "}),"landslide"),
    h("span",{},h("b",{style:"color:#3b82f6",text:"\u25a0 "}),"24 h rain"),h("span",{},h("b",{style:"color:#ef4444",text:"\u2506 "}),"event")));
}
