/* ---------- chat: scripted intents on the model's real outputs ---------- */
const msgs=$("#msgs");
const ALIAS={upper_tamakoshi:["upper tamakoshi","tamakoshi"],kaligandaki_a:["kaligandaki a","kali gandaki","kaligandaki"],middle_marsyangdi:["middle marsyangdi","madhya marsyangdi"],
  marsyangdi:["marsyangdi"],upper_marsyangdi_a:["upper marsyangdi a","upper marsyangdi"],trishuli:["trishuli"],upper_trishuli_3a:["upper trishuli 3a","upper trishuli"],
  devighat:["devighat"],chilime:["chilime"],upper_bhotekoshi:["upper bhotekoshi","bhotekoshi","bhote koshi"],kulekhani_i:["kulekhani i","kulekhani"],khimti_i:["khimti i","khimti"],
  rasuwagadhi:["rasuwagadhi","rasuwa gadhi"],solu_dudhkoshi:["solu dudhkoshi","dudhkoshi","solu"],arun_iii:["arun iii","arun 3","arun"]};
function mentions(q){
  let t=" "+q+" "; const found=[];
  const all=Object.entries(ALIAS).flatMap(([id,a])=>a.map(x=>[x,id])).sort((a,b)=>b[0].length-a[0].length);
  for(const [a,id] of all){ let i; while((i=t.indexOf(a))>=0){ const before=t[i-1], after=t[i+a.length]; if(/[a-z0-9]/.test(before)||/[a-z0-9]/.test(after)) { t=t.slice(0,i)+"~".repeat(a.length)+t.slice(i+a.length); continue; } found.push([i,id]); t=t.slice(0,i)+"~".repeat(a.length)+t.slice(i+a.length); } }
  return [...new Set(found.sort((a,b)=>a[0]-b[0]).map(x=>x[1]))];
}
function parseShocks(q){
  const s={rain:null,spike:null,soil:null}; let m;
  if(/double|twice/.test(q)) s.rain=2; if(/triple/.test(q)) s.rain=3;
  if((m=q.match(/(\d+(?:\.\d+)?)\s*(?:x|\u00d7|times)\b/))) s.rain=+m[1];
  if((m=q.match(/(\d+(?:\.\d+)?)\s*%/))) s.spike=+m[1];
  if(/glof|outburst/.test(q)&&s.spike==null) s.spike=300;
  if(/surge|spike/.test(q)&&s.spike==null) s.spike=100;
  if((m=q.match(/soil[^\d]*(0?\.\d+)/))) s.soil=+m[1]; else if(/saturat/.test(q)) s.soil=.45;
  if(s.rain==null&&s.spike==null&&s.soil==null) s.rain=2;
  return {rain:Math.min(5,Math.max(0,s.rain??1)),spike:Math.min(500,Math.max(0,s.spike??0)),soil:s.soil==null?null:Math.min(.5,Math.max(.2,s.soil))};
}
const describe = s => [s.rain!==1?`${s.rain}\u00d7 rain`:null,s.spike?`+${Math.round(s.spike)}% discharge`:null,s.soil!=null?`soil moisture ${s.soil.toFixed(2)}`:null].filter(Boolean).join(", ");
const lvlCount = (layer="overall")=>{ const c={LOW:0,MODERATE:0,HIGH:0,CRITICAL:0}; D.plants.forEach(p=>c[levelOf(p.id,layer)]++); return c; };
const countTxt = c => LV.slice().reverse().filter(k=>c[k]).map(k=>`${c[k]} ${k.toLowerCase()}`).join(", ");

function addUser(t){ msgs.append(h("div",{class:"m u",text:t})); msgs.scrollTop=msgs.scrollHeight; }
async function addBot({steps=[],text=[],table=null,chips=[]}){
  const ul=h("ul",{class:"steps"}), body=h("div",{class:"body"}), box=h("div",{class:"m a"},ul,body);
  msgs.append(box);
  for(const s of steps){ ul.append(h("li",{text:s})); msgs.scrollTop=msgs.scrollHeight; await sleep(230); }
  for(const t of text) body.append(h("p",{},rich(t)));
  if(table) body.append(table);
  if(chips.length) body.append(h("div",{class:"chips"},chips.map(c=>h("button",{type:"button",onclick:()=>ask(c)},c))));
  msgs.scrollTop=msgs.scrollHeight;
}
const tbl = (head,rows) => h("table",{},h("thead",{},h("tr",{},head.map(x=>h("th",{text:x})))),h("tbody",{},rows.map(r=>h("tr",{},r.map(c=>h("td",{},typeof c==="string"?rich(c):c))))));
const pillOf = s => h("span",{class:`pill ${lvl(s)}`,text:`${pct(s)} ${lvl(s)}`});

const SUGGEST=["Run a patrol","What if a GLOF hits Rasuwagadhi?","What's downstream of Rasuwagadhi?","Which plants are most at risk?","Show the alert queue","How accurate is this?"];

async function answer(raw){
  const q=raw.toLowerCase().replace(/[?!]/g," ").replace(/\s+/g," ").trim(), pl=mentions(q);
  const everywhere=/everywhere|all plants|every plant|across nepal|nationwide|whole country|all of nepal/.test(q);
  const sel=state.sel;

  if(state.mode==="timeline" && /what if|simulat|scenario|suppose|\bif\b|glof|outburst|explain|why\b|driver|compar|briefing|protocol|patrol/.test(q))
    return addBot({text:["The timeline plays back recorded hourly scores, so what-ifs, drivers and patrols are off here. Drag the slider or press play. Switch to **Replay** or **Live** in the header to simulate."],chips:["Which plants are most at risk?","Give me a summary"]});
  if(/\b(reset|clear|undo)\b/.test(q)){ resetAll(); return addBot({steps:["Clearing scenarios"],text:[`Back to the ${isLive()?"live":"replay"} baseline for all plants. The agents re-check everything.`]}); }
  if(/patrol|sweep|fly over|scan all|scan every/.test(q)){
    if(!A.patrol) patrol();
    return addBot({steps:["Handing off to the Watch agent"],text:["Patrol started. The map flies over every plant at HIGH or above, highest first. The **Agents** tab has the log, and the button there stops it."]});
  }
  if(/alert|dispatch|queue|sign.?off|approv|notify/.test(q)&&!/what if|simulat/.test(q)){
    const items=[...A.queue.values()], pend=items.filter(x=>x.status==="pending");
    setTab("agents");
    return addBot({steps:["Reading the dispatch queue"],text:[items.length?`${pend.length} alert${pend.length===1?"":"s"} waiting for sign-off: ${pend.map(x=>link(x.id)).join(", ")||"none"}. Each one is drafted in English and Nepali. Opened the **Agents** tab.`:"No alerts in the queue. Nothing is at HIGH or above right now."]});
  }
  if(/downstream|upstream|cascade/.test(q)){
    const id=pl[0]||sel;
    if(!id) return addBot({text:["Which plant? Try **What's downstream of Rasuwagadhi?**"],chips:["What's downstream of Rasuwagadhi?"]});
    const ds=downstreamOf(id), up=upstreamOf(id);
    if(!ds.length&&!up.length) return addBot({steps:["Tracing the river"],text:[`${link(id)} isn't on a monitored chain of plants (only the Trishuli and Marsyangdi chains are mapped), so there's nothing up or downstream to trace.`]});
    return addBot({steps:["Tracing the river",`Scoring plants on the ${PL[id].river}`],
      table:ds.length?tbl(["Downstream","Straight-line","Risk now"],ds.map(x=>[link(x),km(PL[id],PL[x])+" km",pillOf(overall(x))])):null,
      text:[ds.length?`If ${link(id)} sees a surge, these plants sit below it on the same river. Travel time isn't modelled yet, so distances are straight-line.`:`${link(id)} is the last monitored plant on its chain.`,
        up.length?`Upstream of it: ${up.map(link).join(", ")}.`:""].filter(Boolean),chips:[`What if a GLOF hits ${PL[id].name}?`,"Run a patrol"]});
  }
  if(/accura|reliab|trust|valid|how good|limit|model|backtest|proxy/.test(q)&&!/what if|simulate/.test(q)){
    const f=D.metrics.flood_nowcast,l=D.metrics.landslide_72h;
    return addBot({steps:["Reading leave-one-year-out results","Checking the real-event backtest"],
      text:[`Each year was scored by a model that never saw it. Flood PR-AUC is **${f.pr_auc.toFixed(2)}** against **${f.baselines.persistence_discharge_ratio.pr_auc.toFixed(2)}** for a simple discharge rule, and landslide is **${l.pr_auc.toFixed(2)}** against **${l.baselines.current_id_ratio.pr_auc.toFixed(2)}** for the Nepal rainfall threshold.`,
        "Real events: it flagged Kulekhani on 27 Sep 2024 but missed Upper Tamakoshi that day, and missed both GLOFs because they aren't rain-driven. Labels are proxies, not recorded damage."],chips:["What if a GLOF hits Rasuwagadhi?","Which plants are most at risk?"]});
  }
  if(/\bcompar|\bvs\b|versus/.test(q)&&pl.length>=2){
    const [a,b]=pl;
    return addBot({steps:[`Scoring ${PL[a].name}`,`Scoring ${PL[b].name}`,"Comparing drivers"],
      table:tbl(["","Flood","Landslide"],[[link(a),pillOf(score(a,"flood_nowcast")),pillOf(score(a,"landslide_72h"))],[link(b),pillOf(score(b,"flood_nowcast")),pillOf(score(b,"landslide_72h"))]]),
      text:[`${link(overall(a)>=overall(b)?a:b)} is higher overall. Top flood driver at ${PL[a].name}: ${drivers(a,"flood_nowcast")[0].label.toLowerCase()}. At ${PL[b].name}: ${drivers(b,"flood_nowcast")[0].label.toLowerCase()}.`],chips:[`Explain ${PL[a].name}`,`Explain ${PL[b].name}`]});
  }
  if(/what if|simulat|scenario|suppose|\bif\b/.test(q)||/glof|outburst/.test(q)){
    const s=parseShocks(q);
    if(everywhere){
      const before=lvlCount(), ids=D.plants.map(p=>p.id), changed=ids.filter(id=>lvl(overall(id,DEF()))!==lvl(overall(id,s)));
      ids.forEach(id=>setShocks(id,s)); if(state.sel) buildDrawer(state.sel);
      const after=lvlCount(), top=ranked("overall").slice(0,3).map(link).join(", ");
      return addBot({steps:["Applying scenario to 15 plants","Re-scoring both models","Updating the map"],
        text:[`Scenario: **${describe(s)}** at every plant.`,`Before: ${countTxt(before)}. After: ${countTxt(after)}. ${changed.length} plant${changed.length===1?"":"s"} changed level.`,`Highest now: ${top}.`,
          /glof|outburst/.test(q)?"Reminder: a real GLOF is a discharge event the rain model can't see coming, so this slider is the only way to test one.":"Scores can't go below the observed baseline for these shocks, and the model was tested only up to 5\u00d7 rain and +500% discharge."],chips:["Reset the scenario","Which plants are most at risk?"]});
    }
    const id=pl[0]||sel;
    if(!id) return addBot({text:["Which plant? Try **what if rain doubles at Upper Tamakoshi** or **GLOF surge at Rasuwagadhi**."],chips:["What if rain doubles at Upper Tamakoshi?","What if a GLOF hits Rasuwagadhi?"]});
    const b={f:baseScore(id,"flood_nowcast"),l:baseScore(id,"landslide_72h")};
    setShocks(id,s); openPlant(id);
    const x={f:score(id,"flood_nowcast",s),l:score(id,"landslide_72h",s)}, sat=b.f>.95&&b.l>.95;
    return addBot({steps:[`Opening ${PL[id].name}`,"Applying shocks to model inputs","Re-scoring flood and landslide"],
      text:[`**${PL[id].name}** with **${describe(s)}**:`,
        `Flood ${pct(b.f)} \u2192 **${pct(x.f)}** (${lvl(x.f)}). Landslide ${pct(b.l)} \u2192 **${pct(x.l)}** (${lvl(x.l)}).`,
        sat?"Both scores were already near the ceiling, so there is little room to rise.":`Top flood driver now: ${drivers(id,"flood_nowcast")[0].label.toLowerCase()}.`,
        PL[id].glof_exposed&&s.spike?"This plant is GLOF-exposed, and the model could not have predicted a real outburst. Treat this as a stress test.":""].filter(Boolean),chips:["Open the briefing","Reset the scenario"]});
  }
  if(/briefing|protocol|actions?\b|what should|operator/.test(q)){
    const id=pl[0]||sel||ranked("overall")[0]; openPlant(id); openBriefing(id);
    return addBot({steps:[`Building briefing for ${PL[id].name}`],text:[`Opened the draft operator briefing for ${link(id)}. Action wording is a draft until the domain lead confirms it against each plant's SOP.`]});
  }
  if(/explain|why\b|driver|reason/.test(q)){
    const id=pl[0]||sel; if(!id) return addBot({text:["Which plant should I explain? For example, **Explain Upper Tamakoshi**."],chips:["Explain Kulekhani I","Explain Upper Tamakoshi"]});
    openPlant(id); const f=score(id,"flood_nowcast"), l=score(id,"landslide_72h"), df=drivers(id,"flood_nowcast"), dl=drivers(id,"landslide_72h");
    const say=d=>`${d.label.toLowerCase()} (${d.vtxt}) ${d.shap>0?"raises":"lowers"} it`;
    return addBot({steps:["Reading model drivers (SHAP)",`Opening ${PL[id].name}`],
      text:[`${link(id)} is **${lvl(Math.max(f,l))}** overall: flood ${pct(f)}, landslide ${pct(l)}.`,`Flood: ${say(df[0])}, and ${say(df[1])}.`,`Landslide: ${say(dl[0])}, and ${say(dl[1])}.`,
        PL[id].glof_exposed?"This plant is GLOF-exposed, which the rain-driven models can't see.":""].filter(Boolean),chips:[`What if rain doubles at ${PL[id].name}?`,"Open the briefing"]});
  }
  if(/landslide|slope|slide/.test(q)&&!pl.length&&/only|map|show|layer|worst|top|most/.test(q)){ setLayer("landslide_72h"); return rankAnswer("landslide_72h"); }
  if(/flood|surge|river/.test(q)&&!pl.length&&/only|map|show|layer|worst|top|most/.test(q)){ setLayer("flood_nowcast"); return rankAnswer("flood_nowcast"); }
  if(/worst|top|most|rank|critical|highest|at risk|danger|riskiest|high risk/.test(q)&&!pl.length){ setLayer("overall"); return rankAnswer("overall",/critical/.test(q)); }
  if(/safe|least|lowest|low risk/.test(q)&&!pl.length){
    const ids=ranked("overall").slice(-5).reverse();
    return addBot({steps:["Scoring 15 plants"],table:tbl(["Plant","Overall"],ids.map(id=>[link(id),pillOf(overall(id))])),text:[`Lowest overall risk in ${modeWord()}.`]});
  }
  if(/summary|overview|status|situation|what happened|sept|replay|today/.test(q)&&!pl.length){
    const ids=D.plants.map(p=>p.id), cnt={LOW:0,MODERATE:0,HIGH:0,CRITICAL:0};
    ids.forEach(id=>cnt[lvl(overall(id,DEF()))]++);
    const top=ids.sort((a,b)=>overall(b,DEF())-overall(a,DEF())).slice(0,3).map(link).join(", ");
    return addBot({steps:["Scoring 15 plants","Summarising"],text:[state.mode==="timeline"?`**Timeline**: ${TLD.event.title}, now at ${tlShort(TLS.i)} NPT. Scores are out-of-sample.`:isLive()?`**Live** data, latest hour ${npt(D.replay_as_of)} NPT, from Open-Meteo and GloFAS.`:`Replay of **27 Sep 2024** (${npt(D.replay_as_of)} NPT), the day NDRRMA reported 22 hydropower plants damaged across Nepal.`,`Of 15 monitored plants: ${countTxt(cnt)}. Highest: ${top}.`,Object.keys(state.shocks).length?"A what-if scenario is active on the map, so the map differs from these baseline numbers. Say **reset** to clear it.":""].filter(Boolean),chips:["Which plants are most at risk?","How accurate is this?"]});
  }
  if(pl.length){ openPlant(pl[0]); const id=pl[0];
    return addBot({steps:[`Opening ${PL[id].name}`],text:[`${link(id)}: flood ${pct(score(id,"flood_nowcast"))}, landslide ${pct(score(id,"landslide_72h"))}. ${PL[id].capacity_mw} MW on the ${PL[id].river}, ${PL[id].district}.`],chips:[`Explain ${PL[id].name}`,`What if rain doubles at ${PL[id].name}?`]});
  }
  return addBot({text:["I can run a patrol, trace a river cascade, show the alert queue, rank plants, explain a score, run a what-if, compare two plants, open a briefing, or summarise model accuracy. Try one of these:"],chips:SUGGEST});
}
function rankAnswer(layer,onlyCritical){
  let ids=ranked(layer); const nm={overall:"overall",flood_nowcast:"flood",landslide_72h:"landslide"}[layer];
  if(onlyCritical){ const cr=ids.filter(id=>lvl(layerScore(id,layer))==="CRITICAL"); if(cr.length) ids=cr; }
  ids=ids.slice(0,5);
  return addBot({steps:["Scoring 15 plants",`Ranking by ${nm} risk`,"Updating the map"],
    table:tbl(["Plant","MW","Risk"],ids.map(id=>[link(id),String(PL[id].capacity_mw),pillOf(layerScore(id,layer))])),
    text:[`Highest ${nm} risk ${Object.keys(state.shocks).length?"in the active scenario":"in "+modeWord()}: ${link(ids[0])}. Click a plant name to open it.`,Object.keys(state.shocks).length?"A what-if scenario is on, so these aren't the baseline numbers. Say **reset** to clear it.":""].filter(Boolean),chips:[`Explain ${PL[ids[0]].name}`,"Show landslide risk only"]});
}
let busy=false;
async function ask(t){ t=t.trim(); if(!t||busy) return; busy=true; addUser(t); try{ await answer(t); } catch(e){ console.error(e); await addBot({text:["Something went wrong with that one. Try another question."]}); } busy=false; }
$("#form").addEventListener("submit",e=>{ e.preventDefault(); const i=$("#q"); const v=i.value; i.value=""; ask(v); });
addBot({text:["Hi. I'm replaying **27 Sep 2024**, when floods damaged 22 hydropower plants across Nepal. Ask me anything about the 15 plants on the map."],chips:SUGGEST});
