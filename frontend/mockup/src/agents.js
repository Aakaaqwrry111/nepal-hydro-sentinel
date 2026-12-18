/* ---------- agents: rule-based agents that act on the model's outputs ----------
   Every number they report comes from the scores, drivers and plant data already on the page.
   They never invent travel times, gate settings or sends: alerts are drafts until an operator approves,
   and "send" is simulated until the backend + Telegram hookup exists. */

// River chains, upstream -> downstream. Only plants on the same main stem.
const CHAINS=[
  {river:"Trishuli",ids:["rasuwagadhi","upper_trishuli_3a","trishuli","devighat"],trib:{chilime:"upper_trishuli_3a"}},
  {river:"Marsyangdi",ids:["upper_marsyangdi_a","middle_marsyangdi","marsyangdi"],trib:{}}];
function downstreamOf(id){
  for(const c of CHAINS){
    const i=c.ids.indexOf(id); if(i>=0) return c.ids.slice(i+1);
    if(c.trib[id]) return c.ids.slice(c.ids.indexOf(c.trib[id]));
  }
  return [];
}
function upstreamOf(id){
  for(const c of CHAINS){
    const i=c.ids.indexOf(id); if(i<0) continue;
    return [...c.ids.slice(0,i), ...Object.entries(c.trib).filter(([,j])=>c.ids.indexOf(j)<=i).map(([t])=>t)];
  }
  return [];
}
const km=(a,b)=>{ const R=6371,r=x=>x*Math.PI/180, dLa=r(b.lat-a.lat), dLo=r(b.lon-a.lon);
  const s=Math.sin(dLa/2)**2+Math.cos(r(a.lat))*Math.cos(r(b.lat))*Math.sin(dLo/2)**2; return Math.round(2*R*Math.asin(Math.sqrt(s))); };

const AGENTS=[
  {id:"watch",name:"Watch",role:"Scans all 15 plants for level changes",icon:"M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"},
  {id:"analyst",name:"Analyst",role:"Explains each alert with model drivers",icon:"M4 19V5M4 19h16M8 15l3-4 3 2 5-6"},
  {id:"cascade",name:"Cascade",role:"Finds plants downstream on the same river",icon:"M3 6c3 0 3 3 6 3s3-3 6-3 3 3 6 3M3 12c3 0 3 3 6 3s3-3 6-3 3 3 6 3M3 18h18"},
  {id:"dispatch",name:"Dispatch",role:"Drafts bilingual alerts for sign-off",icon:"M22 2 11 13M22 2l-7 20-4-9-9-4z"}];
const A={gen:0,runGen:0,prev:null,queue:new Map(),running:false,pending:null,patrol:false,timer:null};
const clock=()=>new Date().toLocaleTimeString("en-GB",{hour12:false});

// agent cards
const agrid=$("#agrid");
AGENTS.forEach(a=>agrid.append(h("div",{class:"ag",id:"ag_"+a.id},
  h("div",{class:"agt"},sv("svg",{width:15,height:15,viewBox:"0 0 24 24",fill:"none",stroke:"currentColor","stroke-width":2,"stroke-linecap":"round","stroke-linejoin":"round"},sv("path",{d:a.icon})),
    h("b",{text:a.name}),h("i",{class:"st",title:"status"})),
  h("div",{class:"agr",text:a.role}),h("div",{class:"agl",id:"agl_"+a.id,text:"idle"}))));
function agStatus(id,st,line){ const c=$("#ag_"+id); c.dataset.st=st; if(line!=null) $("#agl_"+id).replaceChildren(rich(line)); }

// log
const alog=$("#alog");
function log(agent,text,kind=""){
  const li=h("li",{class:kind},h("span",{class:"ts",text:clock()}),h("span",{class:"who "+agent,text:agent==="sys"?"System":agent==="quake"?"Seismic":AGENTS.find(a=>a.id===agent).name}),h("span",{class:"tx"},rich(text)));
  alog.prepend(li); while(alog.children.length>150) alog.lastChild.remove();
}
function agentNote(t){ log("sys",t,"warn"); }

// scoring snapshot
const snap=()=>Object.fromEntries(D.plants.map(p=>[p.id,{o:overall(p.id),f:score(p.id,"flood_nowcast"),l:score(p.id,"landslide_72h")}]));
const hotIds=S=>Object.keys(S).filter(id=>S[id].o>=.5).sort((a,b)=>S[b].o-S[a].o);
const mainHz=x=>x.f>=x.l?"flood_nowcast":"landslide_72h";
const mwOf=ids=>Math.round(ids.reduce((a,id)=>a+PL[id].capacity_mw,0)).toLocaleString("en-US");

async function stepAg(id,fn){ agStatus(id,"run","working\u2026"); await sleep(380); if(A.gen!==A.runGen){ agStatus(id,"done","restarting\u2026"); throw {stale:true}; } const line=await fn(); agStatus(id,"done",line); await sleep(160); }

async function runAgents(reason){
  if(A.running){ A.pending=reason; return; }
  A.running=true; A.runGen=A.gen;
  try{
    const S=snap(), P=A.prev, hot=hotIds(S), scn=Object.keys(state.shocks).length>0;
    let targets=[];
    await stepAg("watch",async()=>{
      const c={LOW:0,MODERATE:0,HIGH:0,CRITICAL:0}; Object.values(S).forEach(x=>c[lvl(x.o)]++);
      if(!P){
        log("watch",`Scanned 15 plants (${scanLabel()}). ${countTxt(c)}. **${mwOf(hot)} MW** at HIGH or above.`);
        targets=hot.slice(0,5);
      } else {
        const ch=Object.keys(S).filter(id=>lvl(S[id].o)!==lvl(P[id].o)).sort((a,b)=>S[b].o-S[a].o);
        if(!ch.length) log("watch",`Re-scanned after ${reason}: no plant changed level. ${mwOf(hot)} MW at HIGH+.`);
        ch.slice(0,6).forEach(id=>{ const up=S[id].o>P[id].o, hz=mainHz(S[id]);
          log("watch",`${link(id)}: ${lvl(P[id].o)} \u2192 **${lvl(S[id].o)}** (${HZ[hz].name.toLowerCase()} ${pct(S[id][hz==="flood_nowcast"?"f":"l"])})${scn?" in scenario":""}.`,up?"up":"down"); });
        if(ch.length>6) log("watch",`${ch.length-6} more plants changed level.`);
        if(ch.length) log("watch",`${mwOf(hot)} MW now at HIGH or above.`);
        targets=ch.filter(id=>S[id].o>=.5).slice(0,5);
      }
      return `${hot.length} plants HIGH+ \u00b7 ${mwOf(hot)} MW`;
    });
    await stepAg("analyst",async()=>{
      if(!targets.length){ log("analyst","No new alerts to explain."); return "nothing new"; }
      targets.forEach(id=>{ const hz=mainHz(S[id]);
        if(state.mode==="timeline"){ log("analyst",`${link(id)} ${HZ[hz].name.toLowerCase()} ${pct(S[id][hz==="flood_nowcast"?"f":"l"])}: ${tlWhy(id,hz)}.`); return; }
        const dv=drivers(id,hz), d=dv.find(x=>x.shap>0)||dv[0];
        const what=d.key==="doy_sin"?`monsoon timing (${d.vtxt})`:`${d.label.charAt(0).toLowerCase()+d.label.slice(1)} (${d.vtxt})`;
        log("analyst",`${link(id)} ${HZ[hz].name.toLowerCase()} ${pct(S[id][hz==="flood_nowcast"?"f":"l"])}: biggest push is ${what}.`); });
      return `explained ${targets.length} alert${targets.length>1?"s":""}`;
    });
    await stepAg("cascade",async()=>{
      let n=0;
      targets.forEach(id=>{ const ds=downstreamOf(id); if(!ds.length) return; n++;
        log("cascade",`${link(id)} is upstream of ${ds.map(x=>`${link(x)} (${km(PL[id],PL[x])} km, now ${lvl(S[x].o)})`).join(", ")}. Straight-line distance. Travel time isn't modelled yet.`,"up"); });
      if(!n) log("cascade",targets.length?"No monitored plants downstream of these alerts.":"No new alerts to trace.");
      return n?`${n} cascade${n>1?"s":""} traced`:"no cascades";
    });
    await stepAg("dispatch",async()=>{
      let made=0, esc=0, wd=0;
      hot.forEach(id=>{ const lv=lvl(S[id].o), q=A.queue.get(id);
        if(!q){ A.queue.set(id,{id,level:lv,status:"pending",at:stamp(),scn}); made++; }
        else if(LV.indexOf(lv)>LV.indexOf(q.level)){ Object.assign(q,{level:lv,status:"pending",at:stamp(),scn,esc:true}); esc++; }
        else if(q.status!=="approved") q.level=lv;
      });
      for(const [id,q] of A.queue){ if(S[id].o<.5 && q.status!=="approved"){ A.queue.delete(id); wd++; log("dispatch",`${link(id)} dropped to ${lvl(S[id].o)}. Draft withdrawn.`,"down"); } }
      if(made) log("dispatch",`Drafted ${made} alert${made>1?"s":""} in English and Nepali. Waiting for operator sign-off.`);
      if(esc) log("dispatch",`Escalated ${esc} alert${esc>1?"s":""} to a higher level. Needs sign-off again.`,"up");
      if(!made&&!esc&&!wd) log("dispatch","Queue unchanged.");
      renderQueue();
      const pend=[...A.queue.values()].filter(q=>q.status==="pending").length;
      return `${pend} awaiting sign-off`;
    });
    A.prev=S;
  } catch(e){ if(e&&e.stale){ if(!A.pending) A.pending="mode change"; } else { console.error(e); agentNote("An agent step failed. Scores on the map are unaffected."); } }
  finally{ A.running=false; if(A.pending){ const r=A.pending; A.pending=null; runAgents(r); } }
}

// alert text, built from live scores
const NP_LV={MODERATE:"मध्यम",HIGH:"उच्च",CRITICAL:"अति उच्च"};
const NP_HZ={flood_nowcast:["बाढी","१–६ घण्टा"],landslide_72h:["पहिरो","२४–७२ घण्टा"]};
const NP_ACT={
  flood_nowcast:{HIGH:"आयोजनाको SOP अनुसार बाढी व्यवस्थापनको तयारी गर्नुहोस् र तल्लो तटीय क्षेत्रलाई जानकारी दिनुहोस्।",CRITICAL:"तुरुन्तै बाढी प्रोटोकल सुरु गर्नुहोस् र तल्लो तटीय समुदायलाई सचेत गराउनुहोस्।"},
  landslide_72h:{HIGH:"जोखिमयुक्त भिरालोमा काम सीमित गर्नुहोस् र पेनस्टक मार्ग निरीक्षण गर्नुहोस्।",CRITICAL:"जोखिमयुक्त भिरालोमा काम रोक्नुहोस् र कर्मचारीलाई सुरक्षित स्थानमा सार्नुहोस्।"}};
function alertText(id){
  const p=PL[id], s=sh(id), hz=["flood_nowcast","landslide_72h"].filter(k=>score(id,k,s)>=.5).sort((a,b)=>score(id,b,s)-score(id,a,s));
  const acts=actionsFor(id,s).filter(a=>a.level==="HIGH"||a.level==="CRITICAL");
  const en=`SENTINEL ${lvl(overall(id,s))} \u00b7 ${p.name} (${p.capacity_mw} MW, ${p.river}). `+hz.map(k=>`${HZ[k].long} ${pct(score(id,k,s))} (${HZ[k].horizon})`).join("; ")+". "+acts.map(a=>a.title).join(". ")+".";
  const np=`[सेन्टिनेल चेतावनी] ${p.name}: `+hz.map(k=>{ const x=score(id,k,s); return `${NP_HZ[k][0]} जोखिम ${NP_LV[lvl(x)]} (${pct(x)}, ${NP_HZ[k][1]})`; }).join("; ")+"। "+hz.map(k=>NP_ACT[k][lvl(score(id,k,s))]).join(" ");
  const ds=downstreamOf(id).filter(x=>overall(x)<.5);
  return {en,np,ds};
}
function renderQueue(){
  const box=$("#queue"); box.replaceChildren();
  const items=[...A.queue.values()].sort((a,b)=>(a.status==="approved")-(b.status==="approved")||LV.indexOf(b.level)-LV.indexOf(a.level)||overall(b.id)-overall(a.id));
  const pend=items.filter(q=>q.status==="pending").length;
  $("#qCount").textContent=items.length?`${pend} pending \u00b7 ${items.length} total`:"";
  const b=$("#qBadge"); b.hidden=!pend; b.textContent=pend;
  if(!items.length){ box.append(h("div",{class:"empty",text:"No plant at HIGH or above. The Dispatch agent drafts an alert the moment one crosses."})); return; }
  items.forEach(q=>{
    const t=q.frozen||alertText(q.id), p=PL[q.id];
    box.append(h("div",{class:"qc "+q.status,style:`--c:${COLORS[q.level]}`},
      h("div",{class:"qh"},h("span",{class:`pill ${q.level}`,text:q.level}),h("button",{class:"pl",type:"button",onclick:()=>openPlant(q.id)},p.name),
        h("span",{class:"qm",text:`${q.esc?"escalated":"drafted"} ${q.at}${q.scn?" \u00b7 scenario":""}`})),
      h("div",{class:"qt",text:t.en}),
      h("details",{class:"npd"},h("summary",{text:"नेपाली (Nepali draft)"}),h("div",{class:"qt np",lang:"ne",text:t.np})),
      t.ds.length?h("div",{class:"qn",text:"Cascade: also notify "+t.ds.map(x=>PL[x].name).join(", ")+" (downstream)."}):null,
      h("div",{class:"qsms"},h("span",{class:"k",text:`SMS \u00b7 ${(q.sms||smsText(q.id)).length} chars`}),q.sms||smsText(q.id)),
      q.status==="approved"
        ? sentLine(q)
        : q.status==="sending" ? h("div",{class:"qok",text:"Sending SMS\u2026"})
        : h("div",{class:"qb"},
            h("button",{class:"btn gold",type:"button",onclick:()=>approve(q.id)},"Approve & send"),
            q.status==="held"?h("span",{class:"qm",text:"on hold"}):h("button",{class:"btn",type:"button",onclick:()=>hold(q.id)},"Hold"))));
  });
  box.append(h("div",{class:"draft",style:"margin:2px 2px 0",text:"Nepali is a machine draft. A native speaker should check it before real use."}));
}
/* ---------- real SMS delivery through the backend (backend/notify.py) ---------- */
const SMS={st:null};
const SMS_HZ={flood_nowcast:["Flood","next 1-6h"],landslide_72h:["Landslide","next 1-3d"]};
function smsText(id){  // plain ASCII so it fits one 160-char SMS (Unicode would cut that to 70)
  const p=PL[id], s=sh(id), tag=state.mode==="live"?"":state.mode==="timeline"?"[DRILL] ":"[DEMO] ";
  const hz=["flood_nowcast","landslide_72h"].filter(k=>score(id,k,s)>=.25).sort((a,b)=>score(id,b,s)-score(id,a,s));
  const act=(actionsFor(id,s)[0]||{}).title||"Keep monitoring";
  let t=`${tag}SENTINEL ${lvl(overall(id,s))}: ${p.name} (${Math.round(p.capacity_mw)}MW). ${hz.map(k=>`${SMS_HZ[k][0]} ${pct(score(id,k,s))} ${SMS_HZ[k][1]}`).join(", ")}. ${act}.`;
  const ds=downstreamOf(id).map(x=>PL[x].name), w=` Warn downstream: ${ds.join(", ")}.`;
  if(ds.length && (t+w).length<=160) t+=w;
  return t.replace(/[^\x20-\x7E]/g,"");
}
function extraTo(){ const v=($("#smsTo")?.value||"").trim(); return v?v.split(/[,\s]+/).filter(Boolean).slice(0,2):[]; }
async function postSms(body){
  try{ const r=await fetch(API+"/api/dispatch/send",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(body)});
    const j=await r.json().catch(()=>({})); return r.ok?j:{ok:false,error:j.detail||("HTTP "+r.status)}; }
  catch(e){ return {ok:false,offline:true}; }
}
function sentLine(q){
  const r=q.res||{offline:true};
  if(r.ok&&r.sent) return h("div",{class:"qok sent"},"\u2713 SMS sent "+q.approvedAt+" via "+r.provider_name+(r.to&&r.to.length?" to "+r.to.join(", "):""));
  if(r.ok) return h("div",{class:"qok",text:`Approved ${q.approvedAt}. Dry run: nothing sent. Set a provider in .env.`});
  if(r.offline) return h("div",{class:"qok",text:`Approved ${q.approvedAt}. Simulated send: start the backend to send real SMS.`});
  return h("div",{class:"qok bad"},`Approved ${q.approvedAt}, but the SMS failed: ${r.error}`,h("button",{class:"btn",type:"button",onclick:()=>approve(q.id,true)},"Retry"));
}
async function approve(id,retry){
  const q=A.queue.get(id); if(!q||q.status==="sending") return;
  if(!retry){ q.frozen=alertText(id); q.sms=smsText(id); }
  q.status="sending"; renderQueue();
  const res=await postSms({plant_id:id,level:q.level,text:q.sms,to:extraTo()});
  q.status="approved"; q.approvedAt=stamp(); q.res=res;
  if(res.ok&&res.sent) log("dispatch",`Operator approved ${link(id)}. **SMS sent** via ${res.provider_name}${res.to&&res.to.length?" to "+res.to.join(", "):""}.`,"ok");
  else if(res.ok) log("dispatch",`Operator approved ${link(id)}. Dry run: no SMS left the server.`,"ok");
  else if(res.offline) log("dispatch",`Operator approved ${link(id)}. Simulated send: start the backend to send real SMS.`,"ok");
  else log("dispatch",`Approved ${link(id)}, but the SMS failed: ${res.error}`,"warn");
  renderQueue();
}
async function smsStatus(){
  try{ const r=await fetch(API+"/api/dispatch/status"); SMS.st=r.ok?await r.json():null; }catch(e){ SMS.st=null; }
  renderSmsBar();
}
function renderSmsBar(){
  const b=$("#smsBar"), st=SMS.st; if(!b) return;
  const live=st&&st.configured&&st.provider!=="console";
  const txt=!st?"SMS: simulated (backend not running)":st.provider==="console"?"SMS: dry run. Set a provider in .env to send for real":!st.configured?"SMS: "+st.hint
    :`SMS live via ${st.provider_name}${st.recipients.length?" \u2192 "+st.recipients.join(", "):""}`;
  b.className="smsbar"+(live?" on":"");
  b.replaceChildren(...[h("div",{class:"sbrow"},h("i",{class:"sd"}),h("span",{text:txt}),st?h("button",{class:"btn",type:"button",onclick:sendTest},"Send test"):null),
    st&&st.allow_custom?h("input",{id:"smsTo",type:"tel",inputmode:"numeric",placeholder:"Also text: 98XXXXXXXX (e.g. a judge)","aria-label":"Extra phone number"}):null,
    st&&st.hint&&st.configured?h("div",{class:"small",text:st.hint}):null].filter(Boolean));
}
async function sendTest(){
  const btn=$("#smsBar .btn"); if(btn){ btn.disabled=true; btn.textContent="Sending\u2026"; }
  const r=await postSms({plant_id:"_test",level:"LOW",text:"SENTINEL test: Nepal Hydro Sentinel alerts will reach this number. No action needed.",to:extraTo()});
  if(r.ok&&r.sent) log("dispatch",`Test SMS sent via ${r.provider_name}${r.to&&r.to.length?" to "+r.to.join(", "):""}.`,"ok");
  else if(r.ok) log("dispatch","Test ran as a dry run: nothing sent. Set a provider in .env.");
  else if(r.offline) log("dispatch","Can't reach the backend. Start it with uvicorn to send real SMS.","warn");
  else log("dispatch","Test SMS failed: "+r.error,"warn");
  renderSmsBar();
}
setTimeout(smsStatus,0);  // after live.js defines API
function hold(id){ const q=A.queue.get(id); if(!q) return; q.status="held"; log("dispatch",`Operator put ${link(id)} on hold.`); renderQueue(); }

// patrol: fly the camera over every plant at HIGH or above
async function patrol(){
  const btn=$("#patrolBtn");
  if(A.patrol){ A.patrol=false; return; }
  A.patrol=true; btn.textContent="Stop patrol"; setTab("agents");
  if(state.sel) closeDrawer();
  let ids=ranked("overall").filter(id=>overall(id)>=.5).slice(0,6);
  if(!ids.length) ids=ranked("overall").slice(0,3);
  agStatus("watch","run","patrolling\u2026");
  log("watch",`Patrol started over ${ids.length} plant${ids.length>1?"s":""}, highest risk first.`);
  await sleep(700);
  for(const id of ids){
    if(!A.patrol) break;
    map.flyTo([PL[id].lat,PL[id].lon],11,{duration:1.5}); await sleep(1650);
    if(!A.patrol) break;
    markers[id].openTooltip();
    const x=overall(id), up=upstreamOf(id).filter(u=>overall(u)>=.5);
    log("watch",`Over ${link(id)}: **${pct(x)} ${lvl(x)}**. ${PL[id].capacity_mw} MW on the ${PL[id].river}, ${PL[id].elevation_m} m.${up.length?" Upstream alert at "+up.map(link).join(", ")+".":""}`,x>=.75?"up":"");
    await sleep(1700); markers[id].closeTooltip();
  }
  const done=A.patrol; A.patrol=false; btn.textContent="Run patrol";
  agStatus("watch","done",done?"patrol complete":"patrol stopped");
  log("watch",done?"Patrol complete. Back to the national view.":"Patrol stopped by operator.");
  map.flyToBounds(NEPAL_B,{padding:[10,10],duration:1});
}
$("#patrolBtn").addEventListener("click",patrol);

// react to scenario changes
function onScenario(){
  if(!$("#autoWatch").checked) return;
  clearTimeout(A.timer); A.timer=setTimeout(()=>runAgents("scenario change"),650);
}
$("#autoWatch").addEventListener("change",e=>log("sys",e.target.checked?"Auto-watch on. Agents re-run after every scenario change.":"Auto-watch off. Agents pause until you run a patrol or turn it back on."));

// tabs
function setTab(t){
  document.querySelectorAll(".stabs button").forEach(b=>b.setAttribute("aria-selected",String(b.dataset.tab===t)));
  $("#pAgents").hidden=t!=="agents"; $("#pAsk").hidden=t!=="ask";
  if(t==="ask") $("#msgs").scrollTop=$("#msgs").scrollHeight;
}
document.querySelectorAll(".stabs button").forEach(b=>b.addEventListener("click",()=>setTab(b.dataset.tab)));

log("sys",`Sentinel online. Replaying ${npt(D.replay_as_of)} NPT. 4 agents ready.`);
setTimeout(()=>runAgents("startup"),500);
