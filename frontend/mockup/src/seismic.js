/* ---------- seismic feed: USGS + EMSC earthquakes, polled from the browser ----------
   Config (sources, area, poll interval, watch radius) is data/seismic_feed.json, embedded by build.py at __SEISMIC__.
   Both catalogues are CORS-open, so this runs in replay, timeline and live mode, with or without the backend.
   Quakes are shown beside the model scores and logged for the operator; they never change a flood or landslide score. */
const SQ = __SEISMIC__;
const SQS = {events:[], src:{}, last:null, timer:null, hist:null, days:SQ.window_days.value, seen:new Set(), first:true, busy:false,
  layer:L.layerGroup().addTo(map)};
const SQ_POLL_MS = SQ.poll_seconds.value*1000;
const SQ_R = SQ.watch_radius_km.value;

function sqUrl(s, start, end, minmag){
  const b=SQ.bbox, emsc=s.id==="emsc", p=new URLSearchParams(s.params);
  p.set(emsc?"minlat":"minlatitude",b.minlat); p.set(emsc?"maxlat":"maxlatitude",b.maxlat);
  p.set(emsc?"minlon":"minlongitude",b.minlon); p.set(emsc?"maxlon":"maxlongitude",b.maxlon);
  p.set(emsc?"minmag":"minmagnitude",minmag); p.set("starttime",start); if(end) p.set("endtime",end);
  p.set("limit","500");
  return `${s.url}?${p}`;
}
function sqParse(s, j){
  return (j.features||[]).map(f=>{
    const pr=f.properties||{}, c=(f.geometry||{}).coordinates||[];
    if(s.id==="emsc") return {id:"emsc:"+f.id, src:["EMSC"+(pr.auth&&pr.auth!=="EMSC"?` (${pr.auth})`:"")], t:Date.parse(pr.time), mag:pr.mag, mt:pr.magtype,
      place:pr.flynn_region?pr.flynn_region.charAt(0)+pr.flynn_region.slice(1).toLowerCase():"", lat:c[1], lon:c[0],
      depth:pr.depth!=null?pr.depth:-c[2], url:`https://www.seismicportal.eu/eventdetails.html?unid=${encodeURIComponent(pr.unid||f.id)}`};
    return {id:"usgs:"+f.id, src:["USGS"], t:pr.time, mag:pr.mag, mt:pr.magType, place:pr.place||"", lat:c[1], lon:c[0], depth:c[2], url:pr.url};
  }).filter(e=>Number.isFinite(e.t)&&Number.isFinite(e.lat)&&Number.isFinite(e.lon)&&e.mag!=null);
}
async function sqFetch(s, start, end, minmag){
  const ac=new AbortController(), to=setTimeout(()=>ac.abort(),SQ.request_timeout_seconds.value*1000);
  try{
    const r=await fetch(sqUrl(s,start,end,minmag),{signal:ac.signal});
    if(r.status===204) return [];  // FDSN: no events
    if(!r.ok) throw new Error(`HTTP ${r.status}`);
    return sqParse(s, await r.json());
  } finally { clearTimeout(to); }
}
// one quake reported by both catalogues -> one entry (first kept, sources merged)
function sqMerge(list){
  const out=[];
  for(const e of list.sort((a,b)=>a.t-b.t)){
    const d=out.find(o=>Math.abs(o.t-e.t)<=SQ.dedupe.seconds*1000 && km(o,e)<=SQ.dedupe.km);
    if(d){ d.src=[...new Set([...d.src,...e.src])]; d.ids.push(e.id); } else out.push({...e, ids:[e.id]});
  }
  return out.sort((a,b)=>b.t-a.t);
}
const sqNear = e => D.plants.map(p=>({id:p.id, name:p.name, d:km(p,e)})).sort((a,b)=>a.d-b.d);
const sqIso = ms => new Date(ms).toISOString();
const sqMag = e => `M${Number(e.mag).toFixed(1)}`;

function sqDraw(){
  SQS.layer.clearLayers();
  const now=Date.now();
  for(const e of SQS.events){
    const n=sqNear(e), inR=n.filter(x=>x.d<=SQ_R), age=(now-e.t)/36e5;
    const col=inR.length?"#ef4444":(!SQS.hist&&age<24)?"#f59e0b":"#94a3b8";
    L.circleMarker([e.lat,e.lon],{radius:Math.max(4,3+2*e.mag),color:col,weight:1.5,fillColor:col,fillOpacity:.35})
      .bindPopup(`<b>${sqMag(e)}</b> ${e.place}<br>${npt(sqIso(e.t))} NPT \u00b7 depth ${Math.round(e.depth)} km<br>`+
        `Sources: ${e.src.join(" + ")}<br>Nearest plant: ${n[0].name}, ${n[0].d} km${inR.length>1?` (${inR.length} plants within ${SQ_R} km)`:""}<br>`+
        `<a href="${e.url}" target="_blank" rel="noopener">Catalogue page</a>`)
      .addTo(SQS.layer);
  }
}
function sqChip(){
  const c=$("#quakeChip"); if(!c) return;
  const ok=Object.values(SQS.src).filter(s=>s.ok).length, near=SQS.events.filter(e=>sqNear(e)[0].d<=SQ_R).length;
  c.dataset.st = SQS.hist?"hist": !SQS.last?"wait": !ok?"off": near?"near":"ok";
  $("#quakeTxt").textContent = SQS.hist ? `Seismic \u00b7 ${SQS.hist.label.split(",")[0]}`
    : !SQS.last ? "Seismic\u2026" : !ok ? "Seismic offline"
    : `Seismic \u00b7 ${SQS.events.length} in ${SQS.days} d${near?` \u00b7 ${near} near plants`:""}`;
  c.title = SQS.last ? `Last poll ${new Date(SQS.last).toLocaleTimeString("en-GB",{hour12:false})}. Click for details.` : "Loading quakes";
}
function sqLogNew(e){
  const n=sqNear(e), inR=n.filter(x=>x.d<=SQ_R);
  const where = inR.length ? `Within ${SQ_R} km: ${inR.slice(0,4).map(x=>`[[${x.id}|${x.name}]] ${x.d} km`).join(", ")}${inR.length>4?` and ${inR.length-4} more`:""}.`
    : `Nearest plant: [[${n[0].id}|${n[0].name}]], ${n[0].d} km.`;
  log("quake",`**${sqMag(e)}** ${e.place}, ${npt(sqIso(e.t))} NPT, depth ${Math.round(e.depth)} km (${e.src.join(" + ")}). ${where}${inR.length?" Not a model score: check slopes, intakes and glacial lakes upstream.":""}`, inR.length?"up":"");
}
async function sqLoad(start, end, minmag){
  const res=await Promise.allSettled(SQ.sources.map(s=>sqFetch(s,start,end,minmag)));
  const all=[];
  res.forEach((r,i)=>{ const s=SQ.sources[i];
    SQS.src[s.id] = r.status==="fulfilled" ? {ok:true, n:r.value.length} : {ok:false, err:r.reason&&r.reason.name==="AbortError"?"timed out":String(r.reason&&r.reason.message||r.reason)};
    if(r.status==="fulfilled") all.push(...r.value); });
  return {all, anyOk:res.some(r=>r.status==="fulfilled")};
}
async function sqPoll(){
  if(SQS.busy||SQS.hist) return;
  SQS.busy=true;
  try{
    const start=sqIso(Date.now()-SQS.days*864e5).slice(0,19);
    const wasOff=SQS.last && !Object.values(SQS.src).some(s=>s.ok);
    const {all, anyOk}=await sqLoad(start, null, SQ.min_magnitude.value);
    SQS.last=Date.now();
    if(!anyOk){ if(SQS.first||!wasOff) log("quake","Seismic feed offline: neither USGS nor EMSC answered. Retrying every minute.","warn"); SQS.first=false; sqChip(); return; }
    const ev=sqMerge(all), fresh=ev.filter(e=>!e.ids.some(id=>SQS.seen.has(id)));
    ev.forEach(e=>e.ids.forEach(id=>SQS.seen.add(id)));
    SQS.events=ev; sqDraw(); sqChip();
    if(SQS.first){
      const near=ev.filter(e=>sqNear(e)[0].d<=SQ_R);
      log("quake",`Seismic feed on (${SQ.sources.map(s=>s.label).join(" + ")}, every ${SQ.poll_seconds.value} s). **${ev.length}** quakes M${SQ.min_magnitude.value}+ in the last ${SQS.days} days, ${near.length} within ${SQ_R} km of a plant.`);
      if(near[0]) sqLogNew(near[0]);
      SQS.first=false;
    } else fresh.sort((a,b)=>a.t-b.t).forEach(sqLogNew);
  } finally { SQS.busy=false; }
}
async function sqHistorical(hc){
  SQS.hist=hc; sqChip();
  log("quake",`Loading historical check: ${hc.label} (M${hc.min_magnitude}+). Live polling paused.`);
  const {all, anyOk}=await sqLoad(hc.start.slice(0,19), hc.end.slice(0,19), hc.min_magnitude);
  if(SQS.hist!==hc) return;
  if(!anyOk){ log("quake","Historical check failed: neither catalogue answered.","warn"); return; }
  SQS.events=sqMerge(all); sqDraw(); sqChip();
  const top=[...SQS.events].sort((a,b)=>b.mag-a.mag)[0];
  log("quake",`${hc.label}: **${SQS.events.length}** catalogue quakes M${hc.min_magnitude}+ in the window.`);
  if(top){ sqLogNew(top); map.flyTo([top.lat,top.lon],7.5,{duration:.8}); }
}
function sqLive(days){
  SQS.hist=null; SQS.days=days||SQS.days; SQS.first=true; SQS.seen.clear(); sqChip(); return sqPoll();
}

function openSeismic(){
  const rows=SQS.events.slice(0,60).map(e=>{ const n=sqNear(e), inR=n.filter(x=>x.d<=SQ_R);
    return h("tr",{},
      h("td",{text:npt(sqIso(e.t))}), h("td",{},h("b",{text:sqMag(e)})), h("td",{text:e.place}), h("td",{text:`${Math.round(e.depth)} km`}),
      h("td",{text:inR.length?inR.map(x=>`${x.name} ${x.d} km`).join(", "):`${n[0].name} ${n[0].d} km`, class:inR.length?"sqnear":""}),
      h("td",{},h("a",{href:e.url,target:"_blank",rel:"noopener",text:e.src.join(" + ")})));});
  const cfg=[["Poll interval",`${SQ.poll_seconds.value} s`,SQ.poll_seconds],["Minimum magnitude",`M${SQ.min_magnitude.value}`,SQ.min_magnitude],
    ["Watch radius",`${SQ_R} km`,SQ.watch_radius_km],["Same quake if within",`${SQ.dedupe.seconds} s and ${SQ.dedupe.km} km`,SQ.dedupe]];
  modal(h("div",{class:"wb"},
    h("h2",{text:"Seismic feed"}),
    h("p",{class:"small",text:"Earthquakes from the USGS and EMSC catalogues, polled straight from this page. Quakes are shown for the operator to act on; they don't change the flood or landslide scores."}),
    h("div",{class:"sqsrc"},SQ.sources.map(s=>{ const st=SQS.src[s.id];
      return h("div",{},h("b",{text:s.label}),h("span",{class:"wbb "+(st?st.ok?"ok":"asm":"def"),text:st?st.ok?`OK \u00b7 ${st.n} events`:`OFFLINE \u00b7 ${st.err}`:"WAITING"}));}),
      h("small",{text:SQS.last?`Last poll ${new Date(SQS.last).toLocaleTimeString("en-GB",{hour12:false})}${SQS.hist?" (historical check)":""}`:"Not polled yet"})),
    h("div",{class:"sqbtns"},
      [1,7,30].map(d=>h("button",{class:"btn"+(!SQS.hist&&SQS.days===d?" on":""),type:"button",onclick:async()=>{await sqLive(d); openSeismic();}},d===1?"Last 24 h":`Last ${d} days`)),
      SQ.historical_checks.map(hc=>h("button",{class:"btn"+(SQS.hist===hc?" on":""),type:"button",onclick:async()=>{await sqHistorical(hc); openSeismic();}},hc.label))),
    h("h3",{text:SQS.hist?`${SQS.hist.label} (historical check)`:`Quakes M${SQ.min_magnitude.value}+ in the last ${SQS.days} days`}),
    rows.length?h("table",{class:"wbt sqt"},
      h("thead",{},h("tr",{},["Time (NPT)","Mag","Where","Depth",`Plants within ${SQ_R} km (else nearest)`,"Source"].map(t=>h("th",{text:t})))),
      h("tbody",{},rows)):h("p",{class:"small",text:"No quakes in this window."}),
    SQS.events.length>60?h("p",{class:"small",text:`Showing the latest 60 of ${SQS.events.length}.`}):null,
    h("h3",{text:"Settings"}),
    h("div",{class:"wbrows"},cfg.map(([k,v,c])=>h("div",{class:"wbrow"},h("div",{class:"wbl"},h("b",{text:k}),wbBadge(c.status)),h("div",{class:"wbv",text:v}),h("div",{class:"wbw",text:c.why}))))
  ));
}

(function(){
  const sp=document.querySelector("header .spacer");
  if(sp && !$("#quakeChip")) sp.before(h("button",{class:"chip quake",id:"quakeChip",type:"button",onclick:openSeismic,"data-st":"wait"},
    h("span",{class:"dot"}),h("span",{id:"quakeTxt",text:"Seismic\u2026"})));
  sqChip();
  setTimeout(sqPoll,800);
  SQS.timer=setInterval(sqPoll,SQ_POLL_MS);
  if(new URLSearchParams(location.search).has("seismic")) setTimeout(openSeismic,2500);
})();
