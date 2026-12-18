"use strict";
const D = __DATA__;
const NPL0 = __ADM0__;
const NPL1 = __ADM1__;

/* ---------- helpers ---------- */
const LV = ["LOW","MODERATE","HIGH","CRITICAL"];
const COLORS = {LOW:"#16a34a",MODERATE:"#eab308",HIGH:"#f97316",CRITICAL:"#dc2626"};
const lvl = s => s>=.75?"CRITICAL":s>=.5?"HIGH":s>=.25?"MODERATE":"LOW";
const pct = s => Math.round(s*100)+"%";
const $ = (s,r=document)=>r.querySelector(s);
const HZ = {flood_nowcast:{name:"Flood",long:"Flood nowcast",horizon:"next 1\u20136 hours"}, landslide_72h:{name:"Landslide",long:"Landslide",horizon:"next 1\u20133 days"}};
function h(tag, attrs, ...kids){
  const e=document.createElement(tag);
  for(const [k,v] of Object.entries(attrs||{})){
    if(k==="class") e.className=v; else if(k.startsWith("on")) e.addEventListener(k.slice(2),v);
    else if(k==="text") e.textContent=v; else if(v===true) e.setAttribute(k,""); else if(v!==false&&v!=null) e.setAttribute(k,v);
  }
  for(const c of kids.flat(Infinity)){ if(c==null||c===false) continue; e.append(c.nodeType?c:document.createTextNode(String(c))); }
  return e;
}
const NS="http://www.w3.org/2000/svg";
function sv(tag, attrs, ...kids){ const e=document.createElementNS(NS,tag); for(const [k,v] of Object.entries(attrs||{})) e.setAttribute(k,v); for(const c of kids.flat(Infinity)){ if(c==null) continue; e.append(c.nodeType?c:document.createTextNode(String(c))); } return e; }
const sleep = ms => new Promise(r=>setTimeout(r,ms));
const fmt = v => { const a=Math.abs(v); return a>=1000?Math.round(v).toLocaleString("en-US"): a>=100?String(Math.round(v)): a>=10?v.toFixed(1): v.toFixed(2); };
function rich(text){
  const f=document.createDocumentFragment();
  for(const part of text.split(/(\*\*[^*]+\*\*|\[\[[a-z0-9_]+\|[^\]]+\]\])/g)){
    if(!part) continue;
    if(part.startsWith("**")) f.append(h("b",{text:part.slice(2,-2)}));
    else if(part.startsWith("[[")){ const [id,name]=part.slice(2,-2).split("|"); f.append(h("button",{class:"pl",type:"button",onclick:()=>openPlant(id)},name)); }
    else f.append(document.createTextNode(part));
  }
  return f;
}

/* ---------- data + scoring (interpolates the precomputed grid) ---------- */
const PL = Object.fromEntries(D.plants.map(p=>[p.id,p]));
const link = id => `[[${id}|${PL[id].name}]]`;
const AX = D.axes, R = AX.rain.length, S = AX.spike.length;
const DEF = () => ({rain:1, spike:0, soil:null});
const isDef = s => !s || (s.rain===1 && s.spike===0 && s.soil==null);
const state = { layer:"overall", sel:null, shocks:{}, drvTab:"flood_nowcast", mode:"replay" };
const isLive = () => state.mode==="live";
const modeWord = () => state.mode==="timeline" ? "the timeline at "+tlShort(TLS.i)+" NPT" : isLive() ? "live data" : "the replay";
const sh = pid => state.shocks[pid] || DEF();

function seg(ax,x){ const n=ax.length; if(x<=ax[0]) return [0,0,0]; if(x>=ax[n-1]) return [n-1,n-1,0]; let i=0; while(ax[i+1]<x) i++; return [i,i+1,(x-ax[i])/(ax[i+1]-ax[i])]; }
function layerVal(arr,si,rs,ps){ const g=(r,p)=>arr[(si*R+r)*S+p]; const a=g(rs[0],ps[0])*(1-ps[2])+g(rs[0],ps[1])*ps[2]; const b=g(rs[1],ps[0])*(1-ps[2])+g(rs[1],ps[1])*ps[2]; return a*(1-rs[2])+b*rs[2]; }
function score(pid,hz,s=sh(pid)){
  if(state.mode==="timeline") return tlScore(pid,hz);
  const node = D.grid?.[pid]?.[hz];
  if(!node || !node.s) return 0.1;
  const arr=node.s, rs=seg(AX.rain,s.rain), ps=seg(AX.spike,s.spike);
  if(s.soil==null) return layerVal(arr,0,rs,ps);
  const ss=seg(AX.soil.slice(1),Math.min(Math.max(s.soil,.2),.5));
  return layerVal(arr,ss[0]+1,rs,ps)*(1-ss[2])+layerVal(arr,ss[1]+1,rs,ps)*ss[2];
}
const baseScore=(pid,hz)=>score(pid,hz,DEF());
const overall = (pid,s=sh(pid)) => Math.max(score(pid,"flood_nowcast",s),score(pid,"landslide_72h",s));
const layerScore = (pid,layer=state.layer) => layer==="overall"?overall(pid):score(pid,layer);
const levelOf = (pid,layer=state.layer)=>lvl(layerScore(pid,layer));
const near = (ax,x)=>{ let b=0; ax.forEach((v,i)=>{ if(Math.abs(v-x)<Math.abs(ax[b]-x)) b=i; }); return b; };
function applyShocks(f,s){
  const o={...f}; for(const k of Object.keys(o)) if(k.startsWith("precip_")) o[k]*=s.rain;
  if(s.spike){ const k=1+s.spike/100; o.discharge_m3s*=k; o.discharge_ratio_p95*=k; o.discharge_change_1d_pct+=s.spike; o.discharge_change_3d_pct+=s.spike; }
  if(s.soil!=null){ o.soil_moisture_0_7cm=s.soil; o.soil_moisture_7_28cm=s.soil; }
  return o;
}
const dval=(k,v,u)=>k==="doy_sin"?new Date(D.replay_as_of).toLocaleString("en-GB",{month:"long",timeZone:"UTC"}):(fmt(v)+" "+u).trim();
function drivers(pid,hz,s=sh(pid)){
  const node = D.grid?.[pid]?.[hz];
  if(!node || !node.d) return [];
  const si = s.soil==null?0:1+near(AX.soil.slice(1),s.soil);
  const idx=(si*R+near(AX.rain,s.rain))*S+near(AX.spike,s.spike);
  const f=applyShocks(D.baseFeatures[pid]||{},s);
  const row = node.d[idx] || node.d[0] || [];
  return row.map(([ki,v])=>{ const k=D.featKeys[ki]; return {key:k,label:D.featMeta[k]?.label||k,unit:D.featMeta[k]?.unit||"",value:f[k],shap:v,vtxt:dval(k,f[k],D.featMeta[k]?.unit||"")}; });
}
const npt = iso => new Date(iso).toLocaleString("en-GB",{timeZone:"Asia/Kathmandu",day:"numeric",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit",hour12:false});
$("#replayTxt").textContent = "Replay \u00b7 "+npt(D.replay_as_of)+" NPT";

/* ---------- map ---------- */
const map = L.map("map",{zoomControl:false,minZoom:6,maxZoom:15,zoomSnap:.25});
L.control.zoom({position:"topright"}).addTo(map);
map.attributionControl.setPrefix(false);
const ESRI="https://server.arcgisonline.com/ArcGIS/rest/services/";
const BASES={
  sat:{url:ESRI+"World_Imagery/MapServer/tile/{z}/{y}/{x}",attr:"Imagery &copy; Esri, Maxar, Earthstar Geographics",labels:true,native:17},
  terrain:{url:ESRI+"World_Topo_Map/MapServer/tile/{z}/{y}/{x}",attr:"&copy; Esri, HERE, Garmin, USGS, NGA",labels:false,native:17},
  dark:{url:ESRI+"Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",attr:"&copy; Esri, HERE, Garmin",labels:true,native:16},
  offline:null};
const outerRings = g => { const geoms=(g.type==="FeatureCollection"?g.features.map(f=>f.geometry):[g.geometry||g]); return geoms.flatMap(x=>x.type==="Polygon"?[x.coordinates[0]]:x.type==="MultiPolygon"?x.coordinates.map(p=>p[0]):[]).map(r=>r.map(([lo,la])=>[la,lo])); };
const mask = L.polygon([[[-89,-179],[-89,179],[89,179],[89,-179]],...outerRings(NPL0)],{stroke:false,fillColor:"#020617",fillOpacity:.5,interactive:false});
const adm1 = L.geoJSON(NPL1,{interactive:false}).addTo(map);
const adm0 = L.geoJSON(NPL0,{interactive:false}).addTo(map);
let baseLayer=null, labelLayer=null;
state.base = "sat";
function setBase(k, why){
  if(baseLayer){ map.removeLayer(baseLayer); baseLayer=null; }
  if(labelLayer){ map.removeLayer(labelLayer); labelLayer=null; }
  state.base=k; const b=BASES[k];
  document.querySelectorAll(".basemap button").forEach(x=>x.setAttribute("aria-pressed",String(x.dataset.base===k)));
  document.body.dataset.base=k;
  if(b){
    let loaded=false, errs=0;
    baseLayer=L.tileLayer(b.url,{attribution:b.attr,maxNativeZoom:b.native,maxZoom:15}).addTo(map).bringToBack();
    baseLayer.on("tileload",()=>{ loaded=true; });
    baseLayer.on("tileerror",()=>{ if(++errs>=4 && !loaded && state.base===k) setBase("offline","no network"); });
    if(b.labels) labelLayer=L.tileLayer(ESRI+"Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",{maxNativeZoom:16,maxZoom:15,opacity:.9}).addTo(map);
    if(!map.hasLayer(mask)) mask.addTo(map);
    adm1.setStyle({color:"rgba(255,255,255,.35)",weight:.8,fill:false});
    adm0.setStyle({color:"#e9c98a",weight:2.2,fill:false});
  } else {
    if(map.hasLayer(mask)) map.removeLayer(mask);
    adm1.setStyle({color:"#2b3850",weight:1,fillColor:"#0f1a2c",fillOpacity:1});
    adm0.setStyle({color:"#d4a85a",weight:1.8,fill:false});
  }
  if(why && typeof agentNote==="function") agentNote(`Basemap switched to offline (${why}). The demo keeps working.`);
}
document.querySelectorAll(".basemap button").forEach(b=>b.addEventListener("click",()=>setBase(b.dataset.base)));
const NEPAL_B = L.latLngBounds([[26.3,80.0],[30.5,88.3]]);
const fitNepal = () => map.fitBounds(NEPAL_B,{padding:[10,10]});
fitNepal();
setBase(state.base);
window.addEventListener("resize",()=>{ map.invalidateSize(); if(!state.sel) fitNepal(); });

const markers={};
const sizeOf = p => Math.round(15+19*Math.sqrt(Math.min(p.capacity_mw,900)/900));
function iconFor(p){
  const s=sizeOf(p), lv=levelOf(p.id);
  const cls=`mk ${lv}${state.sel===p.id?" sel":""}${isDef(state.shocks[p.id])?"":" scn"}`;
  return L.divIcon({className:"",html:`<div class="${cls}" style="--c:${COLORS[lv]};width:${s}px;height:${s}px"></div>`,iconSize:[s,s],iconAnchor:[s/2,s/2]});
}
function tipFor(p){
  const f=score(p.id,"flood_nowcast"), l=score(p.id,"landslide_72h");
  return h("div",{class:"tt"},h("b",{text:p.name}),h("div",{class:"small",text:`${p.capacity_mw} MW \u00b7 ${p.river}`}),
    h("div",{class:"r"},h("span",{text:"Flood"}),h("span",{text:`${pct(f)} ${lvl(f)}`})),
    h("div",{class:"r"},h("span",{text:"Landslide"}),h("span",{text:`${pct(l)} ${lvl(l)}`})));
}
for(const p of D.plants){
  const m=L.marker([p.lat,p.lon],{icon:iconFor(p),keyboard:true,title:p.name,riseOnHover:true}).addTo(map);
  m.bindTooltip(()=>tipFor(p),{direction:"top",offset:[0,-8],className:"tt",opacity:1});
  m.on("click",()=>openPlant(p.id));
  markers[p.id]=m;
}
const refreshMarker = id => markers[id].setIcon(iconFor(PL[id]));
function refreshMap(){ D.plants.forEach(p=>refreshMarker(p.id)); renderRank(); renderScn(); }

document.querySelectorAll(".seg button[data-layer]").forEach(b=>b.addEventListener("click",()=>setLayer(b.dataset.layer)));
function setLayer(l){ state.layer=l; document.querySelectorAll(".seg button[data-layer]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.layer===l))); refreshMap(); }
const ranked = (layer=state.layer)=>D.plants.map(p=>p.id).sort((a,b)=>layerScore(b,layer)-layerScore(a,layer));

function renderRank(){
  const box=$("#rank"); box.replaceChildren();
  const cnt={LOW:0,MODERATE:0,HIGH:0,CRITICAL:0}; D.plants.forEach(p=>cnt[levelOf(p.id)]++);
  box.append(h("h3",{text:{overall:"Highest overall risk",flood_nowcast:"Highest flood risk",landslide_72h:"Highest landslide risk"}[state.layer]}));
  const ol=h("ol");
  ranked().slice(0,5).forEach(id=>{ const p=PL[id], s=layerScore(id), lv=lvl(s);
    ol.append(h("li",{},h("button",{type:"button",onclick:()=>openPlant(id)},h("i",{class:"dotl",style:`background:${COLORS[lv]}`}),h("span",{class:"n",text:p.name}),h("span",{class:"mw",text:p.capacity_mw+" MW"}),h("span",{class:"sc",style:`color:${COLORS[lv]}`,text:pct(s)}))));
  });
  box.append(ol, h("div",{class:"counts",style:"margin-top:6px;padding:0 4px 2px"},LV.slice().reverse().map(k=>h("span",{class:`pill ${k}`,text:`${cnt[k]} ${k}`}))));
  box.style.display = state.sel ? "none" : "";
}
function renderScn(){
  const n=Object.keys(state.shocks).length, c=$("#scnChip");
  const hot=D.plants.filter(p=>overall(p.id)>=.5), mw=hot.reduce((a,p)=>a+p.capacity_mw,0);
  $("#mwStat").replaceChildren(h("b",{text:Math.round(mw).toLocaleString("en-US")+" MW"})," at HIGH+ \u00b7 "+hot.length+" of "+D.plants.length+" plants");
  $("#mwStat").classList.toggle("hot",mw>0);
  if(!n){ c.hidden=true; return; }
  c.hidden=false; c.className="chip gold hide-s";
  c.replaceChildren(h("span",{class:"dot"}),`Scenario on ${n} plant${n>1?"s":""}`,h("button",{class:"btn",style:"padding:1px 8px;font-size:11px;margin-left:4px",type:"button",onclick:resetAll},"Reset"));
}
function resetAll(){ state.shocks={}; refreshMap(); if(state.sel) buildDrawer(state.sel); onScenario(); }
function setShocks(pid,s){ if(state.mode==="timeline") return; if(isDef(s)) delete state.shocks[pid]; else state.shocks[pid]={...s}; refreshMarker(pid); renderRank(); renderScn(); onScenario(); }

/* ---------- drawer ---------- */
const drawer=$("#drawer");
function openPlant(id){
  if(!PL[id]) return;
  const prev=state.sel; state.sel=id;
  if(prev&&prev!==id) refreshMarker(prev);
  refreshMarker(id); buildDrawer(id);
  drawer.classList.add("open"); drawer.setAttribute("aria-hidden","false"); $("#rank").style.display="none";
  const shift = window.innerWidth>900 ? Math.min(470,$(".mapwrap").clientWidth)/2 : 0;
  map.flyTo([PL[id].lat,PL[id].lon],Math.max(map.getZoom(),8),{duration:.7});
  map.once("moveend",()=>{ if(state.sel===id) map.panBy([-shift,0],{animate:true,duration:.4}); });
}
function closeDrawer(){
  const prev=state.sel; state.sel=null; drawer.classList.remove("open"); drawer.setAttribute("aria-hidden","true");
  if(prev) refreshMarker(prev);
  renderRank(); map.flyToBounds(NEPAL_B,{padding:[10,10],duration:.6});
}
function buildDrawer(id){
  if(state.mode==="timeline") return tlDrawer(id);
  const p=PL[id]; drawer.replaceChildren();
  const tags=h("div",{class:"tags"},h("span",{class:"tag",text:({ROR:"Run-of-river",PROR:"Peaking run-of-river",STORAGE:"Storage reservoir"})[p.type]||p.type}),h("span",{class:"tag",text:p.basin+" basin"}),
    p.coord_confidence!=="high"?h("span",{class:"tag warn",text:"Location approx. ("+p.coord_confidence+")"}):null,
    p.glof_exposed?h("span",{class:"tag warn",text:"GLOF-exposed"}):null, p.status==="unknown"?h("span",{class:"tag warn",text:"Status unverified"}):null);
  drawer.append(
    h("div",{class:"dhead"},h("div",{},h("h2",{text:p.name}),h("div",{class:"sub",text:`${p.capacity_mw} MW \u00b7 ${p.river} \u00b7 ${p.district}`}),tags),h("button",{class:"x",type:"button","aria-label":"Close panel",onclick:()=>closeDrawer()},"\u00d7")),
    h("div",{class:"dbody"},
      p.glof_exposed?h("div",{class:"callout"},h("b",{text:"Glacial lake outburst risk. "}),"The models run on rain and river flow, and they missed both past GLOFs in the backtest. Use the GLOF surge preset below to simulate one."):null,
      h("div",{class:"sec"},h("h4",{text:"Risk now"}),h("div",{class:"risks",id:"dRisk"})),
      h("div",{class:"sec"},h("h4",{},"Why this score",h("span",{class:"tabs",id:"dTabs"},["flood_nowcast","landslide_72h"].map(k=>h("button",{type:"button","aria-pressed":String(state.drvTab===k),onclick:()=>{state.drvTab=k;updateDrawer();}},HZ[k].name)))),
        h("div",{class:"drv",id:"dWhy"}),h("p",{class:"why",id:"dWhyTxt"})),
      h("div",{class:"sec"},h("h4",{text:"Conditions, last 72 hours"}),h("div",{class:"conds",id:"dConds"}),h("div",{id:"dChart"})),
      h("div",{class:"sec"},h("h4",{text:"What-if simulator"}),simPanel(id)),
      h("div",{class:"sec"},h("h4",{text:"Operator briefing"}),h("div",{id:"dActions"}))));
  updateDrawer();
}
function simPanel(id){
  const box=h("div",{class:"sim"});
  const mk=(key,label,min,max,step)=>{
    const inp=h("input",{type:"range",id:"s_"+key,min,max,step,"aria-label":label});
    inp.addEventListener("input",()=>{ const c={...sh(id)}; c[key]=+inp.value; if(key==="soil") c.soil=+inp.value; setShocks(id,c); updateDrawer(); });
    return h("div",{class:"slider"},h("label",{for:"s_"+key},label,h("span",{id:"v_"+key})),inp);
  };
  const auto=h("input",{type:"checkbox",id:"s_auto"});
  auto.addEventListener("change",()=>{ const c={...sh(id)}; c.soil= auto.checked?null:+$("#s_soil").value; setShocks(id,c); updateDrawer(); });
  box.append(
    h("div",{class:"presets"},[["Extreme monsoon",{rain:3,spike:100,soil:null}],["GLOF surge",{rain:1,spike:300,soil:null}],["Saturated slopes",{rain:1.5,spike:0,soil:.45}],["Reset",DEF()]].map(([n,v])=>h("button",{type:"button",onclick:()=>{ setShocks(id,v); updateDrawer(); }},n))),
    h("div",{style:"height:6px"}), mk("rain","Rainfall multiplier",0,5,.1), mk("spike","Discharge spike",0,500,10), mk("soil","Soil moisture override",.2,.5,.01),
    h("label",{class:"auto"},auto,"Auto (use observed soil moisture)"),
    h("div",{class:"draft",style:"margin-top:8px",text:"Sliders re-score the model on shocked inputs. The soil range (0.20\u20130.50) is the range the model was tested on."}));
  return box;
}
function syncSliders(id){
  const s=sh(id), set=(k,v)=>{ const e=$("#s_"+k); if(e) e.value=v; };
  set("rain",s.rain); set("spike",s.spike); set("soil",s.soil==null?.3:s.soil);
  const a=$("#s_auto"); if(a) a.checked=s.soil==null;
  const sl=$("#s_soil"); if(sl) sl.disabled=s.soil==null;
  const t=(k,x)=>{ const e=$("#v_"+k); if(e) e.textContent=x; };
  t("rain",s.rain.toFixed(1)+"\u00d7"); t("spike","+"+Math.round(s.spike)+"%"); t("soil",s.soil==null?"auto":s.soil.toFixed(2));
}
function updateDrawer(){
  if(state.mode==="timeline") return tlDrawerUpdate();
  const id=state.sel; if(!id) return; const s=sh(id);
  syncSliders(id);
  const rc=$("#dRisk"); rc.replaceChildren();
  for(const hz of ["flood_nowcast","landslide_72h"]){
    const b=baseScore(id,hz), x=score(id,hz,s), lv=lvl(x), d=Math.round((x-b)*100);
    rc.append(h("div",{class:"rc"},h("div",{class:"hz"},HZ[hz].long,h("small",{text:HZ[hz].horizon})),
      h("div",{class:"big",style:`color:${COLORS[lv]}`},pct(x),h("span",{class:`pill ${lv}`,text:lv})),
      h("div",{class:"bar"},h("i",{class:"base",style:`left:${b*100}%`}),h("i",{style:`left:${x*100}%`})),
      h("div",{class:"delta",text:isDef(s)||state.mode==="timeline"?"":`was ${pct(b)} before your scenario (${d>=0?"+":""}${d} pts)`})));
  }
  const dv=drivers(id,state.drvTab,s), mx=Math.max(...dv.map(d=>Math.abs(d.shap)),.01);
  document.querySelectorAll("#dTabs button").forEach((b,i)=>b.setAttribute("aria-pressed",String(["flood_nowcast","landslide_72h"][i]===state.drvTab)));
  const w=$("#dWhy"); w.replaceChildren();
  dv.forEach(d=>w.append(h("div",{class:"d"},h("div",{class:"l"},d.label,h("small",{text:d.vtxt})),
    h("div",{class:"b",title:d.shap>0?"raises risk":"lowers risk"},h("u",{class:d.shap>0?"up":"down",style:`width:${Math.abs(d.shap)/mx*48}%`})))));
  const top=dv[0]; $("#dWhyTxt").textContent = top?`Biggest factor: ${top.label.toLowerCase()} (${top.vtxt}) ${top.shap>0?"pushes risk up":"pulls risk down"}. Red bars raise the score, green bars lower it.`:"";
  const f=applyShocks(D.baseFeatures[id],s), cd=$("#dConds"); cd.replaceChildren();
  [[fmt(f.precip_24h_mm),"mm rain, 24 h"],[fmt(f.precip_72h_mm),"mm rain, 72 h"],[f.soil_moisture_0_7cm.toFixed(2),"topsoil wetness (0\u20131)"],
   [fmt(f.discharge_m3s),"m\u00b3/s discharge"],[(f.discharge_change_1d_pct>=0?"+":"")+Math.round(f.discharge_change_1d_pct)+"%","vs yesterday"],[f.discharge_ratio_p95.toFixed(2)+"\u00d7","of usual high flow"]]
   .forEach(([a,b])=>cd.append(h("div",{},h("b",{text:a}),h("span",{text:b}))));
  $("#dChart").replaceChildren(chart(id,s));
  const ac=$("#dActions"); ac.replaceChildren();
  const acts=actionsFor(id,s);
  if(!acts.length) ac.append(h("div",{class:"small",style:"margin-bottom:8px",text:"No action needed at this level. Continue routine monitoring."}));
  acts.forEach(a=>ac.append(actNode(a)));
  ac.append(h("div",{style:"display:flex;gap:10px;align-items:center;margin-top:4px;flex-wrap:wrap"},h("button",{class:"btn primary",type:"button",onclick:()=>openBriefing(id)},"Open full briefing"),h("span",{class:"draft",text:"Draft wording, pending review by the domain lead."})));
}
const actNode = a => h("div",{class:"act",style:`border-left-color:${COLORS[a.level]}`},h("span",{class:"p",style:`color:${COLORS[a.level]}`,text:`${a.priority} \u00b7 ${HZ[a.hz].name.toUpperCase()}`}),h("b",{text:a.title}),h("span",{text:a.detail}));
function chart(id,s){
  const pts=D.history[id], W=400, H=118, L0=30, Rr=8, T=8, B=22, n=pts.length;
  const rain=pts.map(p=>p.precip_mm), q=pts.map(p=>p.discharge_m3s);
  const mr=Math.max(...rain,...rain.map(v=>v*s.rain),1), mq=Math.max(...q,.01)*1.1;
  const bw=(W-L0-Rr)/n, X=i=>L0+i*bw, svg=sv("svg",{class:"chart",viewBox:`0 0 ${W} ${H}`,role:"img","aria-label":"Rain and discharge over the last 72 hours"});
  const ph=(H-T-B)*.55, base=T+ph;
  svg.append(sv("line",{x1:L0,x2:W-Rr,y1:base,y2:base,stroke:"#2b3850"}));
  rain.forEach((v,i)=>{ const hh=v/mr*ph; svg.append(sv("rect",{x:X(i)+.4,y:base-hh,width:Math.max(bw-.8,.6),height:hh,fill:"#3b82f6",opacity:.85}));
    if(s.rain!==1){ const g=v*s.rain/mr*ph; svg.append(sv("rect",{x:X(i)+.4,y:base-g,width:Math.max(bw-.8,.6),height:g,fill:"none",stroke:"#b8934d","stroke-width":.7})); }});
  const qy=v=>H-B-(v/mq)*(H-B-base-6);
  svg.append(sv("polyline",{points:q.map((v,i)=>`${X(i)+bw/2},${qy(v)}`).join(" "),fill:"none",stroke:"#e6edf7","stroke-width":1.6}));
  if(s.spike){ const x=X(n-1)+bw/2, last=Math.min(q[n-1]*(1+s.spike/100),mq); svg.append(sv("line",{x1:x,x2:x,y1:qy(q[n-1]),y2:Math.max(qy(last),base+2),stroke:"#b8934d","stroke-width":2.5,"stroke-dasharray":"3 2"})); }
  svg.append(sv("text",{x:2,y:T+8},fmt(mr)+" mm"),sv("text",{x:2,y:H-B-2},fmt(mq/1.1)+" m\u00b3/s"));
  [[0,"\u221272h"],[Math.floor(n/3),"\u221248h"],[Math.floor(2*n/3),"\u221224h"],[n-1,"now"]].forEach(([i,t])=>svg.append(sv("text",{x:X(i),y:H-6,"text-anchor":i===n-1?"end":"start"},t)));
  return h("div",{},svg,h("div",{class:"small",style:"display:flex;gap:12px;margin-top:2px;flex-wrap:wrap"},h("span",{},h("b",{style:"color:#3b82f6",text:"\u25a0 "}),"hourly rain"),h("span",{},h("b",{text:"\u2500 "}),"river discharge"),(s.rain!==1||s.spike)?h("span",{style:"color:var(--gold-ink)",text:"\u25a1 simulated"}):null));
}
function actionsFor(id,s){
  const T={
    flood_nowcast:{MODERATE:["ADVISORY","Step up monitoring at the headworks","Review river level and rainfall every hour and keep the control room on watch."],
      HIGH:["WARNING","Prepare flood operations per the plant SOP","Brief shift staff, check spillway and gate readiness, and alert downstream contacts."],
      CRITICAL:["EMERGENCY","Start the flood protocol now","Operate gates per the plant SOP, secure the intake and desander, and warn downstream communities."]},
    landslide_72h:{MODERATE:["ADVISORY","Watch slopes near the penstock and access road","Ask patrols to report new cracks, seepage or debris on slopes above the works."],
      HIGH:["WARNING","Limit work on exposed slopes","Inspect the penstock alignment and headworks slopes, and keep vehicles off unstable sections."],
      CRITICAL:["EMERGENCY","Pause works on exposed slopes and move people","Move staff out of slide-prone camps, close at-risk roads, and inspect only after the rain eases."]}};
  const out=[];
  for(const hz of ["flood_nowcast","landslide_72h"]){ const lv=lvl(score(id,hz,s)); const t=T[hz][lv]; if(t) out.push({hz,level:lv,priority:t[0],title:t[1],detail:t[2]}); }
  return out.sort((a,b)=>LV.indexOf(b.level)-LV.indexOf(a.level));
}

/* ---------- modals ---------- */
function modal(node){
  const root=$("#modalRoot"), close=()=>root.replaceChildren();
  root.replaceChildren();
  const scrim=h("div",{class:"scrim",onclick:e=>{ if(e.target===scrim) close(); },role:"dialog","aria-modal":"true"},h("div",{class:"modal"},node,h("div",{style:"margin-top:16px;text-align:right"},h("button",{class:"btn",type:"button",id:"mClose",onclick:close},"Close"))));
  root.append(scrim); $("#mClose").focus({preventScroll:true});
}
function openBriefing(id){
  const p=PL[id], s=sh(id), acts=actionsFor(id,s), ov=lvl(overall(id,s));
  const rows=["flood_nowcast","landslide_72h"].map(hz=>{ const x=score(id,hz,s); return h("tr",{},h("td",{text:HZ[hz].long}),h("td",{text:HZ[hz].horizon}),h("td",{},h("span",{class:`pill ${lvl(x)}`,text:`${pct(x)} ${lvl(x)}`})));});
  const dr=state.mode==="timeline"?[]:["flood_nowcast","landslide_72h"].flatMap(hz=>drivers(id,hz,s).slice(0,2).map(d=>h("li",{text:`${HZ[hz].name}: ${d.label} (${d.vtxt}) ${d.shap>0?"raises":"lowers"} risk`})));
  modal(h("div",{},
    h("div",{class:"row"},h("div",{},h("h2",{text:`Operator briefing: ${p.name}`}),h("div",{class:"small",text:`${p.capacity_mw} MW \u00b7 ${p.river} \u00b7 ${p.district} \u00b7 data as of ${state.mode==="timeline"?tlShort(TLS.i)+" NPT (timeline)":npt(D.replay_as_of)+" NPT ("+(isLive()?"live":"replay")+")"}`})),h("span",{class:`pill ${ov}`,text:`OVERALL ${ov}`})),
    isDef(s)?null:h("div",{class:"callout",style:"margin-top:10px"},h("b",{text:"Simulated scenario: "}),`rain \u00d7${s.rain.toFixed(1)}, discharge +${Math.round(s.spike)}%${s.soil!=null?", soil moisture "+s.soil.toFixed(2):""}. This is not an observation.`),
    h("h5",{text:"Risk summary"}),h("table",{},h("thead",{},h("tr",{},h("th",{text:"Hazard"}),h("th",{text:"Horizon"}),h("th",{text:"Risk"}))),h("tbody",{},rows)),
    h("h5",{text:"Main drivers"}),h("ul",{style:"margin:0;padding-left:18px"},dr),
    h("h5",{text:"Recommended actions (draft)"}),
    acts.length?acts.map(actNode):h("div",{class:"small",text:"No action needed at this level."}),
    h("h5",{text:"Read this first"}),
    h("p",{class:"small",style:"margin:0",text:"Scores are calibrated probabilities of a proxy event, not recorded damage. Action wording is a draft for the domain lead to confirm against each plant's SOP. Nepali version: pending."})));
}
function openAbout(){
  const m=D.metrics, f=m.flood_nowcast, l=m.landslide_72h, v=a=>a==null?"n/a":a.toFixed(3);
  const verdict=b=>{ const mx=Math.max(b.flood_nowcast?.peak_score??0,b.landslide_72h?.peak_score??0); return mx>=.5?["Flagged","HIGH"]:mx>=.25?["Partial","MODERATE"]:["Missed","LOW"]; };
  const chip=x=>h("span",{class:"sc-chip",style:`background:var(--${lvl(x)}-bg);color:var(--${lvl(x)}-ink)`,text:pct(x)});
  modal(h("div",{},
    h("h2",{text:"About the model"}),
    h("div",{class:"small",text:`v${D.version} \u00b7 XGBoost, monotone, Platt-calibrated \u00b7 15 plants \u00b7 hourly 2006\u20132026 \u00b7 each year scored by a model that never saw it`}),
    h("h5",{text:"Skill vs simple rules (PR-AUC, leave-one-year-out)"}),
    h("table",{},h("thead",{},h("tr",{},["Model","Ours","Best simple rule","Early warning only: ours vs rule"].map(t=>h("th",{text:t})))),
      h("tbody",{},
        h("tr",{},h("td",{text:"Flood nowcast"}),h("td",{text:v(f.pr_auc)}),h("td",{text:`${v(f.baselines.persistence_discharge_ratio.pr_auc)} (discharge persistence)`}),h("td",{text:`${v(f.onset.model.pr_auc)} vs ${v(f.onset.persistence.pr_auc)}`})),
        h("tr",{},h("td",{text:"Landslide 72 h"}),h("td",{text:v(l.pr_auc)}),h("td",{text:`${v(l.baselines.current_id_ratio.pr_auc)} (Nepal rain threshold)`}),h("td",{text:`${v(l.onset.model.pr_auc)} vs ${v(l.onset.current_id_ratio.pr_auc)}`})))),
    h("p",{class:"small",text:"Flood numbers are leak-safe: river discharge is lagged one day, as at serve time. Early-warning skill beats the persistence rule, but the absolute score is low. The landslide model only modestly beats the Dahal & Hasegawa (2008) rainfall threshold it is built on."}),
    h("h5",{text:"Backtest on real events (out-of-sample peaks)"}),
    h("table",{},h("thead",{},h("tr",{},["Date","Plant / event","Flood","Landslide","Verdict"].map(t=>h("th",{text:t})))),
      h("tbody",{},D.backtest.map(b=>{ const vd=verdict(b);
        return h("tr",{},h("td",{text:b.date}),h("td",{},h("b",{text:PL[b.plant].name}),h("div",{class:"small",text:b.what})),h("td",{},chip(b.flood_nowcast.peak_score)),h("td",{},chip(b.landslide_72h.peak_score)),
          h("td",{},b.kind==="glof"?h("span",{class:"pill",style:"background:#e2e8f0;color:#334155",text:"GLOF: not rain-driven"}):h("span",{class:`pill ${vd[1]}`,text:vd[0]})));}))),
    h("h5",{text:"Known limits"}),
    h("ul",{class:"small",style:"margin:0;padding-left:18px;line-height:1.6"},
      ["Labels are proxies built from river flow and a published Nepal rainfall threshold, not recorded damage.","ERA5 rain is about 25 km wide and smooths local cloudbursts (it missed Upper Tamakoshi on 27 Sep 2024).","GLOFs are not rain-driven, so the models miss them by design. That is what the GLOF surge preset is for.","River flow is daily GloFAS, so the 1\u20136 h nowcast is really next-day resolution.","This replay uses the final model, which saw 2024, so its scores here are an illustration. The table above is the honest test."].map(t=>h("li",{text:t})))));
}
$("#aboutBtn").addEventListener("click",openAbout);
document.addEventListener("keydown",e=>{ if(e.key==="Escape"){ if($("#modalRoot").firstChild) $("#modalRoot").replaceChildren(); else if(state.sel) closeDrawer(); }});
renderRank(); renderScn();
