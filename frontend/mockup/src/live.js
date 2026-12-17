/* ---------- live mode: swap the replay for the backend's live bundle ----------
   The backend (uvicorn backend.main:app) serves /api/bundle?mode=live with the same shape as data.json:
   plants, baseFeatures, history and a What-If grid computed from live Open-Meteo + GloFAS inputs.
   Everything else (map, sliders, agents, chat) runs unchanged on whichever data is loaded. */
const API = location.protocol.startsWith("http") ? "" : "http://localhost:8000";
const REPLAY_DATA = {plants:D.plants, baseFeatures:D.baseFeatures, history:D.history, grid:D.grid, replay_as_of:D.replay_as_of};
const LIVE_EVERY_MS = 15*60*1000;
let liveTimer=null, liveBusy=false, liveReq=0;

function modeChip(){
  const c=$("#replayChip");
  c.classList.toggle("live",isLive());
  c.classList.toggle("tl",state.mode==="timeline");
  $("#replayTxt").textContent = state.mode==="timeline" ? "Timeline \u00b7 "+tlShort(TLS.i)+" NPT" : isLive() ? "Live \u00b7 latest hour "+npt(D.replay_as_of)+" NPT" : "Replay \u00b7 "+npt(D.replay_as_of)+" NPT";
  document.querySelectorAll(".modeseg button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.mode===state.mode)));
  $("#refreshBtn").hidden=!isLive();
}
function applyData(d, mode, keepAgents){
  Object.assign(D,{plants:d.plants, baseFeatures:d.baseFeatures, history:d.history, grid:d.grid, replay_as_of:d.replay_as_of});
  for(const k of Object.keys(PL)) delete PL[k];
  Object.assign(PL,Object.fromEntries(D.plants.map(p=>[p.id,p])));
  state.mode=mode; state.shocks={};
  modeChip(); refreshMap();
  if(state.sel) buildDrawer(state.sel);
  if(!keepAgents){ A.prev=null; A.gen++; A.queue.clear(); renderQueue(); }
}
async function fetchBundle(refresh){
  let r;
  try{ r=await fetch(`${API}/api/bundle?mode=live${refresh?"&refresh=true":""}`); }
  catch(e){ throw Object.assign(new Error("Can't reach the backend at "+(API||location.origin)+"."),{offline:true}); }
  const j=await r.json().catch(()=>({}));
  if(!r.ok) throw new Error(j.detail||`Backend answered HTTP ${r.status}.`);
  return j;
}
function liveHelp(msg, offline){
  modal(h("div",{},
    h("h2",{text:"Live mode isn't available"}),
    h("p",{class:"small",text:msg}),
    offline?h("div",{},
      h("h5",{text:"Start the backend"}),
      h("p",{class:"small",text:"In a terminal, from the project folder (the one with backend/, ml/ and data/):"}),
      h("pre",{class:"code",text:"pip install -r requirements.txt\nuvicorn backend.main:app --port 8000"}),
      h("p",{class:"small",text:"Then open http://localhost:8000 and press Live again. The first live load takes about 15 seconds."}))
    :h("p",{class:"small",text:"The backend is running but couldn't fetch live weather (Open-Meteo or GloFAS). Check the internet connection, then try again."}),
    h("p",{class:"small",style:"margin-top:10px",text:"The replay keeps working with no backend and no internet."})));
}
async function setMode(m){
  if(m==="timeline"){ liveReq++; if(state.mode==="timeline") return; clearInterval(liveTimer); liveTimer=null; tlEnter(); return; }
  if(state.mode==="timeline"){ liveReq++; tlExit(); if(m==="replay") return; }
  if(m==="replay"){
    liveReq++;  // cancels a live load still in flight
    if(state.mode==="replay") return;
    clearInterval(liveTimer); liveTimer=null;
    applyData(REPLAY_DATA,"replay");
    log("sys","Back to the 27 Sep 2024 replay.");
    runAgents("switch to replay"); return;
  }
  if(liveBusy||state.mode==="live") return;
  liveBusy=true; const btn=$('.modeseg button[data-mode="live"]'); btn.textContent="Live\u2026";
  log("sys","Fetching live data for 15 plants from the backend\u2026");
  try{
    const my=++liveReq;
    const b=await fetchBundle(false);
    if(my!==liveReq){ log("sys","Live load cancelled. Staying on the replay."); return; }
    applyData({...b, replay_as_of:b.as_of},"live");
    log("sys",`Live. Latest hour ${npt(b.as_of)} NPT. Source: ${b.source}.${b.stale_plants?.length?" Stale: "+b.stale_plants.join(", ")+".":""}`,"ok");
    runAgents("live data");
    clearInterval(liveTimer); liveTimer=setInterval(()=>refreshLive(false),LIVE_EVERY_MS);
  } catch(e){
    log("sys","Live mode unavailable: "+e.message+" Staying on the replay.","warn");
    liveHelp(e.message, e.offline);
  } finally { liveBusy=false; btn.textContent="Live"; }
}
async function refreshLive(force){
  if(!isLive()||liveBusy) return;
  liveBusy=true; const rb=$("#refreshBtn"); rb.disabled=true; rb.textContent="Refreshing\u2026";
  try{
    const b=await fetchBundle(force);
    if(!isLive()) return;
    if(b.as_of===D.replay_as_of && !force){ log("sys",`No newer data yet (latest hour ${npt(b.as_of)} NPT).`); return; }
    applyData({...b, replay_as_of:b.as_of},"live",true);
    log("sys",`New live data: latest hour ${npt(b.as_of)} NPT.`,"ok");
    runAgents("new live data");
  } catch(e){ log("sys","Live refresh failed: "+e.message+" Keeping the last live data.","warn"); }
  finally { liveBusy=false; rb.disabled=false; rb.textContent="Refresh"; }
}
document.querySelectorAll(".modeseg button").forEach(b=>b.addEventListener("click",()=>setMode(b.dataset.mode)));
$("#refreshBtn").addEventListener("click",()=>refreshLive(true));
modeChip();
if(new URLSearchParams(location.search).get("mode")==="live") setTimeout(()=>setMode("live"),300);
