"use strict";
const $=q=>document.querySelector(q);
const studio=$("#studio"), page=$("#page"), modal=$("#modal"), alertBox=$("#alert");
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const when=t=>t?new Date(t).toLocaleString():"";
const prefix="/api/v1/";
let data, worlds, wid="default", tab=location.hash.split("/")[0]==="#logs"?"Model logs":location.hash.split("/")[0]==="#quests"?"Quests":location.hash==="#chats"?"Chats":location.hash==="#map"?"Map":location.hash==="#activity"?"Activity":location.hash==="#users"?"Users":location.hash==="#settings"?"Settings":"Characters", timer, serial=0, selected="", working=false;
const base=()=>prefix+"worlds/"+encodeURIComponent(wid)+"/admin/";
const icons={
 Characters:"M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21a8 7 0 0 1 16 0",
 Quests:"M5 3h14v18H5zM8 9l2 2 5-5M8 16h8",
 Homes:"M2 11l10-9 10 9M5 9v12h14V9M9 21v-8h6v8",
 Items:"M3 9h18v12H3zM3 9V4h18v5M9 9v3h6V9",
 Map:"M3 5l6-3 6 3 6-3v17l-6 3-6-3-6 3zM9 2v17M15 5v17",
 Activity:"M2 12h5l3-9 4 18 3-9h5",
 Chats:"M3 4h14v10H9l-5 4v-4H3zM18 9h3v10h-2v3l-5-3h-4v-3",
 Sessions:"M3 4h18v13H9l-6 4zM7 9h10m-10 4h5",
 Users:"M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21a7 7 0 0 1 14 0M16 4q6 4 0 8m2 3q4 2 4 6",
 Objects:"M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10",
 World:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2q-9 10 0 20 9-10 0-20",
 "Model logs":"M5 3h14v18H5zM9 8h6m-6 4h6m-6 4h4",
 Settings:"M3 6h5m4 0h9M3 18h10m4 0h4M8 3h4v6H8zM13 15h4v6h-4z"
};
const button=(text,cmd,id="",cls="")=>`<button type="button" class="${cls}" data-cmd="${cmd}" data-id="${esc(id)}">${esc(text)}</button>`;
const option=(id,label,v)=>`<option value="${esc(id)}" ${id===v?"selected":""}>${esc(label)}</option>`;
const field=(key,label,v="",type="text",attrs="")=>`<label>${label}${type==="area"?
  `<textarea name="${key}" ${attrs}>${esc(v)}</textarea>`:
  `<input name="${key}" type="${type}" value="${esc(v)}" ${attrs}>`}</label>`;
const nameField=v=>field("name","Name",v,"text","required");
const details=(title,body)=>`<details><summary>${esc(title)}</summary><div class="stack">${body}</div></details>`;
const submit=label=>`<button class="primary">${esc(label)}</button>`;
const empty=text=>`<p class="card hint">${esc(text)}</p>`;
const passport=id=>id==="narrator"?"Narrator":[...data.npcs,...data.users].find(n=>n.id===id)?.name||id;
const quantities=items=>Object.entries(items||{}).map(([id,q])=>q+" × "+(data.objects.find(o=>o.id===id)?.name||id)).join(", ")||"Nothing";
const provider=(v,override=false)=>`<label>Provider<select name="provider">${override?option("","App default",v):""}${option("llama.cpp","llama.cpp",v)}${option("ollama","Ollama",v)}</select></label>`;
function toast(msg,error=false){
  clearTimeout(timer);
  (modal.open?modal:document.body).append(alertBox);
  alertBox.className=error?"error":"";
  alertBox.textContent=msg;
  alertBox.hidden=false;
  timer=setTimeout(()=>alertBox.hidden=true,5000);
}
function signedOut(){
  serial++;
  modal.close();
  page.replaceChildren();
  modal.replaceChildren();
  studio.hidden=true;
  $("#gate").hidden=false;
  $("#login").reset();
  dirty=false;
  draft=null;
  data=null;
  selected="";
  tab=location.hash.split("/")[0]==="#logs"?"Model logs":location.hash.split("/")[0]==="#quests"?"Quests":location.hash==="#chats"?"Chats":location.hash==="#map"?"Map":location.hash==="#activity"?"Activity":location.hash==="#users"?"Users":location.hash==="#settings"?"Settings":"Characters";
}
async function request(path,body){
  const res=await fetch(path,{cache:"no-store",...(body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})});
  const result=await res.json().catch(()=>({}));
  if(!res.ok){
    if(res.status===401||res.status===403) signedOut();
    throw Error(typeof result.detail==="string"?result.detail:JSON.stringify(result.detail||res.statusText));
  }
  return result;
}
async function guard(fn){
  if(working)return;
  working=true;
  serial++;
  try{await fn()}catch(err){toast(err.message,true)}finally{working=false}
}
async function load(poll=false){
  const mark=++serial;
  if(poll&&tab==="Map"&&$("#body")?.refresh)return $("#body").refresh();
  if(poll&&tab==="Characters"&&$("#body")?.refresh){
    const board=await request(base()+"characters");
    if(mark===serial&&!modal.open)return $("#body").refresh(board);
    return;
  }
  const list=poll?worlds:await request(prefix+"worlds");
  if(mark!==serial)return;
  if(!list.some(w=>w.id===wid))wid=list[0].id;
  const snapshot=await request(base()+"state");
  if(mark!==serial)return;
  worlds=list;
  data=snapshot;
  if(poll){
    if(tab==="Users"&&!modal.open&&$("#body").dataset.accounts!==JSON.stringify(data.accounts))render();
    if(tab==="Quests"&&!modal.open&&$("#quest-cards"))$("#quest-cards").refresh();
    if(tab==="Sessions"&&selected&&!modal.open)showSession();
    if(tab==="Chats"&&!modal.open&&$("#chat-history"))$("#chat-history").refresh();
    if(tab==="Model logs"&&!modal.open&&$("#log-summary"))$("#log-summary").refresh();
    if(tab==="Activity"&&!modal.open&&$("#timeline")){
      const clock=$("#world-clock");
      if(!clock.contains(document.activeElement))clock.innerHTML=clockPanel();
      $("#timeline").refresh();
      const transit=$("#transit");
      if(!transit.contains(document.activeElement))transit.innerHTML=travelPanel();
    }
    return;
  }
  $("#gate").hidden=true;
  studio.hidden=false;
  $("#worlds").innerHTML=`<select aria-label="World" id="switch">${worlds.map(w=>option(w.id,w.name,wid)).join("")}</select>`;
  $("nav").innerHTML=Object.entries(icons).map(([t,d])=>`<button data-cmd="tab" data-id="${t}" class="${t===tab?"active":""}"><svg viewBox="0 0 24 24"><path d="${d}"/></svg>${t}</button>`).join("");
  $("nav .active").scrollIntoView({block:"nearest",inline:"nearest"});
  dirty=false;
  draft=null;
  render();
}
// Keep location and schedule edits in a single draft until Save world.
let draft,dirty=false;
function markDirty(){
  dirty=true;
  $("#draftStatus").textContent="Unsaved changes";
}
function canLeave(){
  return !dirty||confirm("Discard unsaved changes?");
}
window.addEventListener("beforeunload",e=>{
  if(dirty){e.preventDefault();e.returnValue=true}
});
function ancestry(locations,id){
  const chain=[], byId=new Map(locations.map(p=>[p.id,p]));
  let place=byId.get(id);
  while(place&&!chain.includes(place)){
    chain.unshift(place);
    place=byId.get(place.parent);
  }
  return chain;
}
function placeName(locations,id){
  return ancestry(locations,id).map(p=>p.name).join(" › ");
}
function ordered(locations){
  return locations.slice().sort((a,b)=>placeName(locations,a.id).localeCompare(placeName(locations,b.id)));
}
function locationSelect(locations,value="",fallback="No specific location",key="location",label="Location",exclude=""){
  const choices=ordered(locations).filter(p=>!exclude||!ancestry(locations,p.id).some(a=>a.id===exclude));
  return `<label>${label}<select name="${key}" ${fallback?"":"required"}>${option("",fallback||"Select a location",value)}${choices.map(l=>option(l.id,placeName(locations,l.id),value)).join("")}</select></label>`;
}
function repeatRows(list,renderRow,initial=[]){
  function append(value){
    const row=document.createElement("div");
    row.className="subrow stack";
    row.innerHTML=renderRow(value)+`<button type="button" class="danger">Remove</button>`;
    row.querySelector("button").onclick=()=>row.remove();
    list.append(row);
    return row;
  }
  for(const entry of initial)append(entry);
  list.nextElementSibling.onclick=()=>append({}).querySelector("input,select,textarea").focus();
}
function rowsValue(list,body){
  return Array.from(list.children,row=>{
    const value={};
    for(const input of row.querySelectorAll("input,select,textarea")){
      value[input.name]=input.type==="checkbox"?input.checked:input.type==="number"?input.valueAsNumber:input.value.trim();
      delete body[input.name];
    }
    return value;
  });
}
const check=(key,label,value)=>`<label class="inline"><input name="${key}" type="checkbox" ${value?"checked":""}>${label}</label>`;
const where=(id,w=data.world)=>id?placeName(w.locations||[],id)||"Former location":w.name||data.world.name;
const routeLine=(r,w=data.world)=>[where(r.vehicle,w),where(r.origin,w)+" → "+where(r.destination,w)].join(" · ");
const stamp=time=>String(time||"").replace("T"," ").slice(0,16);
function clockPanel(){
  const w=data.world, run=w.experiment;
  const time=`<div><p class="eyebrow">World time · ${esc(w.name)}</p><h2>${esc(stamp(data.local_time))}</h2><small>${esc(w.timezone)}</small></div>`;
  if(run){
    const hours=Math.min(run.hours,run.duration);
    const day=Math.min(Math.floor(hours/24)+1,Math.ceil(run.duration/24));
    return `<div class="row">${time}<span class="tag">${esc(run.status)}</span></div>
      <div class="row"><strong>Day ${day} of ${Math.ceil(run.duration/24)}</strong>
        <span>${esc(hours)} of ${esc(run.duration)} world hours</span></div>
      <progress aria-label="Experiment progress" value="${esc(hours)}" max="${esc(run.duration)}"></progress>
      <small>Read-only experiment · Decisions every ${esc(run.step)} world hours</small>`;
  }
  return `<div class="row">${time}${button("Take one turn","think","","primary")}</div>
    <p>${esc(w.speed??1)}× real time · ${w.autonomous!==false?"Idle checks every "+esc(w.idle_minutes??30)+" world minutes per resident.":"Autonomous decisions paused."}
    <small>Change the pace in World.</small></p>`;
}

function eventPlace(id){
  return id?(data.world.locations.find(x=>x.id===id)?.name||"Former location"):(data.world.experiment?"Town Square":data.world.name);
}
// Use the full admin timeline in commit order, before applying filters or pagination.
function conversations(rows){
  const groups=new Map();
  for(const e of rows){
    if(e.session&&e.operation==="private"&&!e.failed)groups.set(e.session,{turns:[],names:[]});
  }
  for(const e of rows)groups.get(e.session)?.turns.push(e);
  for(const s of data.sessions||[]){
    const group=groups.get(s.id);
    if(group)group.names=(s.npcs||[]).map(passport);
  }
  for(const group of groups.values()){
    if(!group.names.length)group.names=[...new Set(group.turns.map(t=>t.npc).filter(Boolean))].map(passport);
  }
  return groups;
}
function eventOutcome(e){
  return `<p>${esc(e.outcome||"No outcome recorded.")}</p>
    <div class="inline">
      ${e.log?button("View model exchange","log",e.log):""}
      ${e.experience_log?button("Memory decision","log",e.experience_log):""}
    </div>
    ${e.memory_kinds?.length?`<small>Saved · ${esc(e.memory_kinds.join(", "))}</small>`:""}`;
}
function conversationDetail(group,selected){
  return `<strong class="eyebrow">Private conversation · ${esc(group.names.join(" and "))}</strong>
    <small>All recorded turns in order, including those outside the filters.</small>
    ${group.turns.map((t,i)=>`<article class="card stack">
      <small>Turn ${i+1} · ${esc(stamp(t.at))}${t.id===selected?" · Selected event":""}</small>
      <strong>${esc(t.npc?passport(t.npc):"World")} · ${esc(t.summary)}</strong>
      ${eventOutcome(t)}
    </article>`).join("")}`;
}
function eventCard(e,group){
  const destination=e.destination!=null&&e.destination!==e.location?" → "+eventPlace(e.destination):"";
  return `<details class="event" data-event="${esc(e.id)}">
    <summary>
      <time datetime="${esc(e.at)}">${esc(stamp(e.at).slice(11))}</time>
      <span class="event-description">
        <span class="inline"><strong>${esc(e.npc?passport(e.npc):"World")}</strong><span class="tag">${esc(e.kind)}</span></span>
        <span>${esc(e.summary)}</span>
        <small>${esc(eventPlace(e.location)+destination)}</small>
      </span>
    </summary>
    <div class="event-detail">
      ${group?conversationDetail(group,e.id):'<strong class="eyebrow">Outcome</strong>'+eventOutcome(e)}
    </div>
  </details>`;
}

function timelinePanel(){
  const people=data.npcs.map(n=>`<label><input type="checkbox" name="actor" value="${esc(n.id)}">${esc(n.name)}</label>`).join("");
  const places=ordered(data.world.locations).map(l=>option(l.id,eventPlace(l.id))).join("");
  return `<section class="stack" id="timeline">
    <div class="row"><h2>Activity timeline</h2><small id="timeline-count" role="status"></small></div>
    <details id="timeline-filters">
      <summary>Filter timeline <span class="hint" id="timeline-active"></span></summary>
      <div class="stack">
      <div class="row"><strong>Characters</strong><button type="button" id="timeline-reset">Clear filters</button></div>
      <div class="actors">${people||"<small>No characters yet.</small>"}</div>
      <div class="timeline-fields">
        <label>Location<select id="timeline-place"><option value="*">All locations</option>${option("",eventPlace(""))}${places}</select></label>
        <label>Activity type<select id="timeline-type"><option value="">All activities</option></select></label>
        <label>From date<input type="date" id="timeline-start"></label>
        <label>To date<input type="date" id="timeline-end"></label>
      </div>
      <small>World dates are inclusive. Select one or more characters, or leave all clear to include everyone.</small>
      </div>
    </details>
    <button type="button" hidden id="timeline-new">Show new activity</button>
    <div id="timeline-events"></div>
    <button type="button" hidden id="timeline-more">Show older activity</button>
  </section>`;
}

function setupTimeline(){
  const filters=$("#timeline-filters"), list=$("#timeline-events"), more=$("#timeline-more"), latest=$("#timeline-new");
  const place=$("#timeline-place"), type=$("#timeline-type"), from=$("#timeline-start"), to=$("#timeline-end");
  filters.open=window.matchMedia("(min-width:801px)").matches;
  let limit=40, rendered="";
  function update(poll=false){
    const rows=data.timeline||[];
    const known=new Set(Array.from(type.options,o=>o.value));
    for(const kind of new Set(rows.map(e=>e.kind))){
      if(!known.has(kind))type.add(new Option(kind,kind));
    }
    const actors=new Set(Array.from(filters.querySelectorAll("input:checked"),i=>i.value));
    const invalid=from.value&&to.value&&from.value>to.value;
    const matches=rows.filter(e=>
      (!actors.size||actors.has(e.npc))&&(!type.value||type.value===e.kind)&&
      (place.value==="*"||place.value===e.location||place.value===e.destination)&&
      (!from.value||e.at.slice(0,10)>=from.value)&&(!to.value||e.at.slice(0,10)<=to.value)
    ).reverse().sort((a,b)=>Date.parse(b.at)-Date.parse(a.at));
    const visible=matches.slice(0,limit);
    const groups=conversations(rows);
    const record=e=>JSON.stringify([e,groups.get(e.session)]);
    const signature=JSON.stringify(visible.map(record));
    const chosen=actors.size+[type.value,place.value!=="*",from.value,to.value].filter(Boolean).length;
    $("#timeline-active").textContent=chosen?" · "+chosen+" selected":"";
    $("#timeline-count").textContent=matches.length+" of "+rows.length+" events";
    // Keep an expanded record, keyboard focus and the reader's scroll position stable.
    if(poll&&signature===rendered)return;
    if(poll&&(list.querySelector("details[open]")||list.contains(document.activeElement)||list.getBoundingClientRect().top<0)){
      latest.hidden=false;return;
    }
    latest.hidden=true;
    rendered=signature;
    const old=new Map(Array.from(list.querySelectorAll("details"),el=>[el.dataset.event,el]));
    const fragment=document.createDocumentFragment();
    let date="";
    for(const e of visible){
      if(date!==e.at.slice(0,10)){
        date=e.at.slice(0,10);
        const heading=document.createElement("h3");
        heading.textContent=date;
        fragment.append(heading);
      }
      const node=old.get(e.id);
      if(node&&node.dataset.record===record(e))fragment.append(node);
      else{
        const template=document.createElement("template");
        template.innerHTML=eventCard(e,groups.get(e.session));
        const card=template.content.firstElementChild;
        card.dataset.record=record(e);
        card.open=!!node?.open;
        fragment.append(card);
      }
    }
    list.replaceChildren(fragment);
    if(!matches.length)list.innerHTML=empty(invalid?"Choose an end date on or after the start date.":rows.length?"No events match these filters.":"Waiting for the first recorded event.");
    more.hidden=matches.length<=limit;
  }
  filters.onchange=()=>{limit=40;update()};
  $("#timeline-reset").onclick=()=>{
    filters.querySelectorAll("input[type=checkbox]").forEach(i=>i.checked=false);
    place.value="*";type.value=from.value=to.value="";
    filters.onchange();
  };
  latest.onclick=()=>update();
  more.onclick=()=>{limit+=40;update()};
  update();
  $("#timeline").refresh=()=>update(true);
}

function activity(body){
  body.innerHTML=`<section id="world-clock" class="card stack">${clockPanel()}</section>
    ${timelinePanel()}<div id="transit" class="stack">${travelPanel()}</div>`;
  setupTimeline();
}

function travelPanel(){
  const w=data.world;
  const journeys=(w.journeys||[]).slice().reverse();
  const routes=w.routes||[];
  const travelling=j=>!j.arrived;
  const local=value=>new Date(value).toLocaleString(undefined,{timeZone:w.timezone,dateStyle:"medium",timeStyle:"short"});
  return `
    <section class="card stack">
      <h2>Departures</h2>
      ${routes.map(r=>{
        const vehicle=w.locations.find(l=>l.id===r.vehicle);
        const underway=journeys.some(j=>j.vehicle===r.vehicle&&travelling(j));
        const used=r.departure&&w.departures?.[r.id]===r.departure;
        const unavailable=underway?"In transit":used?"Schedule closed":(vehicle?.parent||"")!==r.origin?"Away from origin":"";
        return `<article class="row lore"><div><h3>${esc(r.name)}</h3>
          <p>${esc(routeLine(r))}</p><small>${esc(stamp(r.departure)||"Manual")} · ${esc(r.hours)} h</small></div>
          ${unavailable?`<span class="tag busy">${unavailable}</span>`:w.experiment?"":button("Depart now","depart",r.id)}</article>`;
      }).join("")||"<small>Define a ship or wagon and a route in World.</small>"}
    </section>
    <section class="card stack"><h2>Journey history</h2>
      ${journeys.map(j=>`<article class="row lore"><div><h3>${esc(routes.find(r=>r.id===j.route)?.name||"Journey")}</h3>
        <p>${esc(routeLine(j))}</p><small>${esc(local(j.start))} → ${esc(local(j.end))} · ${esc(passport(j.actor)||"Scheduled")}</small></div>
        <span class="tag ${travelling(j)?"busy":""}">${travelling(j)?"In transit":"Arrived"}</span></article>`).join("")||"<small>No journeys recorded yet.</small>"}
    </section>`;
}
function placement(id){
  const p=[...data.npcs,...data.users].find(p=>p.id===id);
  popup("Move "+p.name,locationSelect(data.world.locations,p.location,data.world.name)+
    "<small>Administrative placement bypasses ordinary walking distances. Check open sessions before moving.</small>","move",id,"Move");
}
function scheduleLine(r){
  return `${locationSelect(data.world.locations,r.location,data.world.name,"appointment")}
    <div class="grid">${field("date","Date · blank for daily",r.date,"date")}
    ${field("time","Start time",r.time||"09:00","time","step=60 required")}
    ${field("minutes","Minutes",r.minutes??60,"number","min=1 max=10080 step=1 required")}</div>
    ${check("mandatory","Mandatory attendance",r.mandatory)}`;
}
function routeEditor(id){
  const r=draft.routes.find(entry=>entry.id===id)||{};
  const vehicles=draft.locations.filter(p=>p.vehicle);
  if(!vehicles.length)throw Error("Add a ship or wagon under Locations before creating a route.");
  const stops=draft.locations.filter(p=>!ancestry(draft.locations,p.id).some(a=>a.vehicle));
  const timescale=r.hours>=24&&r.hours%24===0?24:1;
  popup((id?"Edit":"Add")+" route",`
    ${nameField(r.name)}
    <label>Vehicle<select name="vehicle" required>
    ${vehicles.map(p=>option(p.id,placeName(draft.locations,p.id),r.vehicle)).join("")}</select></label>
    <div class="grid">${locationSelect(stops,r.origin??vehicles[0].parent,data.world.name,"origin","Origin")}
    ${locationSelect(stops,r.destination,data.world.name,"destination","Destination")}</div>
    <div class="grid">${field("hours","Duration",(r.hours??1)/timescale,"number","required min=0 step=any")}
    <label>Unit<select name="unit">${option(1,"Hours",timescale)}${option(24,"Days",timescale)}</select></label></div>
    ${field("departure","Scheduled departure · optional",r.departure,"datetime-local","step=60")}
    <small>Use local world time for a single scheduled departure or leave this blank for manual departures.</small>
    <div class="inline">${check("players","Players aboard can depart",r.players)}${check("npcs","NPCs aboard can depart",r.npcs)}</div>
  `,"routes",id,"Apply to draft");
  if(!id)$("dialog [name=vehicle]").onchange=e=>{
    $("dialog [name=origin]").value=vehicles.find(p=>p.id===e.target.value).parent||"";
  };
}
function worldEditor(body,w){
  draft={routes:[...(w.routes||[])],locations:[...(w.locations||[])],events:[...(w.events||[])]};
  const zones=Intl.supportedValuesOf?.("timeZone")||[];
  body.innerHTML=`<form class="stack" data-form="world">
    <section class="card stack">
      <div class="grid">${nameField(w.name)}
        ${field("timezone","Time zone · IANA",w.timezone||"Europe/Copenhagen","text","required list=zones")}
        <datalist id="zones">${["UTC",...zones].map(z=>option(z,z)).join("")}</datalist></div>
      <div class="grid">${field("description","Description",w.description,"area")}${field("environment","Environment",w.environment,"area")}</div>
      <div class="grid">${field("knowledge","Shared knowledge",w.knowledge,"area")}${field("rules","World rules",w.rules,"area")}</div>
    </section>
    <section class="card stack">
      <h2>Time and activity</h2>
      <div class="grid">
        ${field("speed","World speed · multiple of real time",w.speed??1,"number","required min=0.1 max=1000 step=any")}
        ${field("conversation_limit","Spontaneous private chat · maximum speaker turns",w.conversation_limit??12,"number","required min=3 max=100 step=1")}
        ${field("idle_minutes","Idle time per resident · world minutes",w.idle_minutes??30,"number","required min=1 max=1440 step=1")}
      </div>
      ${check("autonomous","Allow autonomous NPC decisions in the background",w.autonomous!==false)}
      <small>Use Activity to take a single turn or inspect journeys.</small>
    </section>
    <section class="card stack">
      <div class="row"><h2>Locations</h2>${button("+ Add location","locations")}</div>
      <small>Choose a parent to nest places. Ships and wagons can carry passengers between locations.</small>
      <div id="locations" class="stack"></div>
    </section>
    <section class="card stack">
      <div class="row"><h2>Routes</h2>${button("+ Add route","routes")}</div>
      <div id="routes" class="stack"></div>
    </section>
    <section class="card stack">
      <div class="row"><h2>Events</h2>${button("+ Add event","events")}</div>
      <small>Events follow the world time zone. Leave the date blank for an event that repeats daily.</small>
      <div id="events" class="stack"></div>
    </section>
    <div class="actions"><small id="draftStatus" role="status">Save all changes together</small>${submit("Save world")}</div>
  </form>`;
  body.querySelector("form").oninput=markDirty;
  renderLore();
}
function renderLore(){
  for(const kind of ["locations","events","routes"]){
    const rows=kind==="locations"?ordered(draft.locations):draft[kind];
    $("#"+kind).innerHTML=rows.map(r=>{
      const place=r.location?placeName(draft.locations,r.location):"Everywhere";
      const schedule=kind==="events"?
        `<small>${esc(place)} · ${esc(r.date||"Daily")} · ${esc(r.time)} · ${esc(r.minutes)} min</small>`:
        kind==="routes"?`<p>${esc(routeLine(r,draft))}</p><small>${esc(stamp(r.departure)||"Manual")} · ${esc(r.hours)} h · ${r.players?"Players · ":""}${r.npcs?"NPCs · ":""}Admin</small>`:
        `<small>${esc([r.vehicle,r.size,r.distance].filter(Boolean).join(" · "))}</small>`;
      return `<article class="row lore"><div><h3>${esc(kind==="locations"?placeName(draft.locations,r.id):r.name)}</h3>${schedule}
        <p class="hint">${esc(r.description)}</p>${kind==="locations"?`<small>${esc(r.environment)}</small>`:""}</div>
        <div class="inline">${button("Edit",kind,r.id)}${r.home_owner?"Private home":button("Remove","remove-"+kind,r.id,"danger")}</div></article>`;
    }).join("")||`<small>No ${kind} yet.</small>`;
  }
}
function editLore(kind,id){
  const r=draft[kind].find(entry=>entry.id===id)||{};
  const event=kind==="events";
  popup((id?"Edit ":"Add ")+(event?"event":"location"),nameField(r.name)+
    field("description","Description",r.description,"area")+
    (event?locationSelect(draft.locations,r.location,"Everywhere")+
      `<div class="grid">${field("date","Date · leave blank for daily",r.date,"date")}
      ${field("time","Start time",r.time||"12:00","time","step=60 required")}</div>`+
      field("minutes","Duration in minutes",r.minutes??60,"number","required min=1 max=10080 step=1"):
      locationSelect(draft.locations,r.parent,data.world.name,"parent","Parent location",id)+
      `<label>Type<select name="vehicle">${option("","Place",r.vehicle)}${option("ship","Ship",r.vehicle)}${option("wagon","Wagon",r.vehicle)}</select></label>
      <div class="grid">${field("size","Size",r.size)}${field("distance","Distance to parent",r.distance)}</div>`+
      field("environment","Environment",r.environment,"area")),
    kind,id,"Apply to draft");
  if(r.home_owner)for(const key of ["parent","vehicle"])$("dialog [name="+key+"]").disabled=true;
}
function removeLore(kind,id){
  if(kind==="locations"&&draft.events.some(e=>e.location===id)){
    throw Error("Move or remove events at this location first.");
  }
  if(kind==="locations"&&(draft.locations.some(p=>p.parent===id)||
      draft.routes.some(r=>[r.origin,r.destination,r.vehicle].includes(id)))){
    throw Error("Reassign nested locations and routes before removing this location.");
  }
  const row=draft[kind].find(r=>r.id===id);
  if(row&&confirm("Remove “"+row.name+"” from this draft?")){
    draft[kind]=draft[kind].filter(r=>r.id!==id);
    markDirty();
    renderLore();
  }
}
function applyLore(kind,body){
  body.name=body.name.trim();
  if(!body.name)throw Error("Enter a name.");
  if(kind==="locations"&&!body.vehicle&&draft.routes.some(r=>r.vehicle===body.id)){
    throw Error("Reassign this vehicle’s routes before changing it into a place.");
  }
  if(kind==="routes"){
    body.hours=Number(body.hours)*Number(body.unit);
    delete body.unit;
    body.players=!!body.players;
    body.npcs=!!body.npcs;
    if(!(body.hours>0&&Number.isFinite(body.hours)))throw Error("Enter a positive duration.");
    if(body.origin===body.destination)throw Error("Choose different endpoints.");
    if([body.origin,body.destination].some(id=>ancestry(draft.locations,id).some(l=>l.id===body.vehicle))){
      throw Error("A vehicle cannot travel into itself.");
    }
  }
  if(kind==="events")body.minutes=Number(body.minutes);
  if(body.id){
    draft[kind]=draft[kind].map(r=>r.id===body.id?{...r,...body}:r);
  }else{
    body.id=Array.from(crypto.getRandomValues(new Uint8Array(12)),b=>b.toString(16).padStart(2,"0")).join("");
    draft[kind].push(body);
  }
  modal.close();
  markDirty();
  renderLore();
}
function questEditorOptions(){
  const copies=itemList().filter(i=>!i.reward_for&&!itemType(i).consumable).map(i=>({
    id:i.id,name:itemLabel(i)+" · "+holderName(i.holder),writable:!!itemType(i).writable,
    transferable:itemType(i).portable!==false&&itemType(i).tradeable!==false,visible:i.visibility==="visible"
  }));
  return {...data.quest_options,...data.phase18,copies,discoveries:data.world.discoveries||[]};
}
function editQuest(source){
  popup(source?"Reuse quest":"New quest","");
  modal.append(QuestBook.editor(questEditorOptions(),true,b=>guard(async()=>{
    const result=await request(base()+"quests",b);
    if(!Array.isArray(result))throw Error("Expected independent assignments.");
    modal.close();
    await load();
    toast("Created "+result.length+" quest "+(result.length===1?"record":"records"));
  }),source));
}

function matchingQuests(rows,filter){
  if(filter==="all")return rows;
  if(filter==="assigned")return rows.filter(q=>q.status==="active"&&q.assigned);
  if(filter==="accepted")return rows.filter(q=>q.status==="active"&&!q.assigned);
  return rows.filter(q=>q.status===filter);
}

function characterQuests(rows,id,role,status){
  const relevant=rows.filter(q=>role==="assignee"?q.assignee===id:role==="issuer"?q.issuer===id:
    q.assignee===id||q.issuer===id);
  return matchingQuests(relevant,status);
}
function showCharacterQuests(n){
  popup(n.name+" · Quests",`
    <div class="stack">
      <div class="inline"><label>Role<select id="actor-quest-role">
        <option value="all">All involvement</option><option value="assignee">Received</option><option value="issuer">Issued</option>
      </select></label><label>Status<select id="actor-quest-state">
        <option value="all">All statuses</option><option value="offered">Offered</option>
        <option value="active">All active</option><option value="assigned">Assigned</option>
        <option value="accepted">Accepted</option><option value="completed">Resolved</option>
        <option value="declined">Declined</option><option value="abandoned">Abandoned</option>
        <option value="cancelled">Cancelled</option>
      </select></label></div>
      <small id="actor-quest-count" role="status"></small><div id="actor-quest-list"></div>
    </div>`);
  const role=$("#actor-quest-role"),status=$("#actor-quest-state"),list=$("#actor-quest-list");
  function draw(){
    const total=characterQuests(data.quests,n.id,role.value,"all");
    const quests=matchingQuests(total,status.value);
    $("#actor-quest-count").textContent="Showing "+quests.length+" of "+total.length+" · "+
      matchingQuests(total,"active").length+" active · "+matchingQuests(total,"offered").length+" offered · "+
      matchingQuests(total,"completed").length+" resolved";
    if(!quests.length){
      list.innerHTML=empty(total.length?"No quests match this status.":"No quests in this role.");
      return;
    }
    list.replaceChildren(QuestBook.journal({...data,quests}));
  }
  role.onchange=status.onchange=draw;
  draw();
}

function questBoard(body){
  body.innerHTML=`<div id="investigation"></div><section id="quest-journal" class="stack"><div class="row"><label>Quest status<select id="quest-filter">
    <option value="all">All quests</option><option value="offered">Offered</option>
    <option value="active">All active</option><option value="assigned">Assigned</option>
    <option value="accepted">Accepted</option><option value="declined">Declined</option>
    <option value="abandoned">Abandoned</option><option value="completed">Resolved</option><option value="cancelled">Cancelled</option>
    </select></label><small id="quest-count" role="status"></small></div><div id="quest-cards"></div></section>`;
  const filter=$("#quest-filter"),cards=$("#quest-cards");
  function commission(){
    popup("New commission","");
    const opts=questEditorOptions();
    modal.append(QuestBook.editor(opts,true,b=>guard(async()=>{
      await request(base()+"commissions",b);
      modal.close();
      await load(true);
      draw(true);
      toast(b.giver==="discovery"?"Commission created. Link it under Object discoveries.":"Commission created");
    }),null,true));
  }
  function manage(section,record){
    const discoveries=section==="discoveries";
    const submit=body=>guard(async()=>{
      const saved=await request(base()+(discoveries?"discoveries":"knowledge"),body);
      modal.close();
      await load(true);
      if(!discoveries)investigate(data,!data.trial_mode||data.grant_enabled,saved.id);
      toast(discoveries?"Discovery links updated":"Knowledge saved");
    });
    if(section==="archive"){
      if(confirm((record.archived?"Restore":"Archive")+" “"+record.topic+"”? History will be preserved.")){
        submit({id:record.id,archived:!record.archived});
      }
      return;
    }
    popup(discoveries?"Object discoveries":record?"Edit knowledge":"New knowledge","");
    const editor=discoveries?Investigation.discoveryEditor:Investigation.claimEditor;
    modal.append(editor(questEditorOptions(),record,submit));
  }
  const investigate=Investigation.mount($("#investigation"),$("#quest-journal"),commission,manage);
  function resolve(q,action){
    popup({complete:"Mark done",cancel:"Cancel quest",reward:"Edit reward"}[action],"");
    modal.append(QuestBook.resolution(data.quest_options,q,action,b=>guard(async()=>{
      await request(base()+"resolve",b);
      modal.close();
      await load(true);
      draw(true);
      toast("Quest updated · "+q.title);
    })));
  }
  function reoffer(q){
    guard(async()=>{
      if(!confirm("Assign “"+q.title+"” to "+passport(q.assignee)+" now? Current requirements will be checked and the existing history kept."))return;
      const result=await request(base()+"reoffer",{id:q.id});
      await load(true);
      draw(true);
      toast((result.status==="completed"?"Resolved":"Assigned")+" · "+q.title);
    });
  }
  let previous="";
  function draw(force=false){
    const writable=!data.trial_mode||data.grant_enabled;
    investigate(data,writable);
    const rows=matchingQuests(data.quests,filter.value);
    const signature=JSON.stringify([filter.value,rows,data.quests.length,writable]);
    if(!force&&(signature===previous||cards.querySelector("details[open]")||cards.contains(document.activeElement)))return;
    previous=signature;
    $("#quest-count").textContent=rows.length+" of "+data.quests.length+" quests";
    if(rows.length)cards.replaceChildren(QuestBook.journal({...data,quests:rows},null,writable?editQuest:null,writable?reoffer:null,data.quest_resolution_enabled?resolve:null));
    else cards.innerHTML=empty("No quests match this view.");
  }
  filter.onchange=()=>draw(true);
  cards.refresh=draw;
  draw();
}

function characterBoard(body){
  const key="npc-studio.characters."+wid;
  const ids=data.npcs.map(n=>n.id);
  let picked=new Set();
  try{
    const saved=JSON.parse(localStorage.getItem(key));
    if(Array.isArray(saved))picked=new Set(saved.filter(id=>ids.includes(id)));
  }catch{}
  body.innerHTML=`<section class="card character-filter">
    <div class="row"><strong id="visible-count"></strong><small id="live-clock"></small></div>
    <div id="board-sky"></div>
    <div class="inline" role="group" aria-label="Show characters">
      <button type="button" value="">All characters</button>
      ${data.npcs.map(n=>`<button type="button" value="${esc(n.id)}">${esc(n.name)}</button>`).join("")}
    </div></section>
    <div class="cards" id="resident-cards">${data.npcs.map(n=>`<article class="card stack">
      <div class="row"><img alt="" src="${esc(n.portrait||"/static/portraits/1.svg")}"><span class="tag"></span></div>
      <div><h2>${button(n.name,"actorHistory",n.id,"character-name")}</h2><p class="hint">${esc(n.description)}</p></div>
      <div class="current-activity"><strong></strong><span></span><small></small></div>
      <div class="resident-plan" hidden><strong>Current plan</strong><p></p></div>
      <button type="button" class="rhythm-button" data-cmd="rhythm" data-id="${esc(n.id)}"><strong>Rhythm</strong><span></span></button>
      <button type="button" class="rhythm-button work-button" data-cmd="workplaces" data-id="${esc(n.id)}"><strong>Workplaces</strong><span></span></button>
      ${characterLinks(n)}
      <div class="inline">${button("Quests","actorQuests",n.id)}${button("Action history","actorHistory",n.id)}</div>
      <div class="inline">${button("Edit character","npc",n.id)}${homeButton(n)}${n.status==="draft"?"":button("Move","move",n.id)+button("Condition","condition",n.id)}</div>
      <small class="vitals"></small></article>`).join("")||empty("Create a character to begin your world.")}</div>`;
  const cards=[...body.querySelectorAll("#resident-cards article")];
  const buttons=[...body.querySelectorAll(".character-filter button")];
  function filter(){
    buttons.forEach(b=>b.setAttribute("aria-pressed",b.value?picked.has(b.value):!picked.size));
    cards.forEach((card,i)=>card.hidden=!!picked.size&&!picked.has(ids[i]));
    $("#visible-count").textContent="Showing "+(picked.size||ids.length)+" of "+ids.length;
  }
  for(const b of buttons)b.onclick=()=>{
    if(!b.value)picked.clear();
    else if(!picked.delete(b.value))picked.add(b.value);
    try{localStorage.setItem(key,JSON.stringify([...picked]))}catch{}
    filter();
  };
  filter();
  body.refresh=board=>{
    if(board.rows.length!==ids.length||board.rows.some((r,i)=>{
      const n=data.npcs[i];
      return r.id!==n.id||r.name!==n.name||r.status!==n.status;
    }))return load();
    $("#live-clock").textContent="World time · "+stamp(board.at)+" · "+(board.trial||"Live");
    $("#board-sky").textContent=phaseLabel(board.sky);
    board.rows.forEach((r,i)=>{
      const card=cards[i],n=data.npcs[i],last=r.last;
      const signature=JSON.stringify(r);
      if(card.signature===signature)return;
      card.signature=signature;
      const badge=card.querySelector(".tag");
      badge.textContent=r.current;
      badge.classList.toggle("busy",!["Idle","Draft","Resting","Sleeping"].includes(r.current));
      card.querySelector(".current-activity strong").textContent=r.location;
      card.querySelector(".current-activity span").textContent=last?
        (last.failed?"Last attempt failed · ":"Last action · ")+last.summary:"No action recorded yet";
      card.querySelector(".current-activity small").textContent=last?stamp(last.at):"";
      card.querySelector(".rhythm-button span").textContent=rhythmLine(r);
      const plan=card.querySelector(".resident-plan");
      plan.hidden=!r.plan;
      plan.querySelector("p").textContent=r.plan||"";
      card.querySelector(".work-button span").textContent=r.work?
        [r.work.location,r.work.start+"–"+r.work.end,r.work.status].join(" · "):"No shifts";
      const journal=r.quests||{
        total:characterQuests(data.quests,n.id,"all","all").length,
        active:characterQuests(data.quests,n.id,"assignee","active").length
      };
      card.querySelector('[data-cmd="actorQuests"]').textContent="Quests · "+journal.active+" active assigned · "+journal.total+" total";
      card.querySelector(".vitals").textContent=n.status==="draft"?"Approve a home to release this character.":conditionLine(r);
      card.querySelectorAll(".character-links button").forEach((btn,j)=>{
        const label=["Appointments","Memories","Relationships","Inventory"][j];
        const count=r[label.toLowerCase()];
        btn.querySelector("strong").textContent=count;
        btn.setAttribute("aria-label",r.name+" · "+label+" · "+count);
      });
    });
  };
  body.refresh(data.character_board);
}

function render(){
  const titles={
    Quests:!data.trial_mode||data.grant_enabled?button("+ New quest","quest","","primary"):"",
    Characters:`<div class="inline">${button("Daylight","daylight")}${button("+ New character","npc","","primary")}</div>`,
    Sessions:button("+ NPC conversation","start","","primary"),
    Items:!data.trial_mode||data.grant_enabled?button("+ Place item","placeItem","","primary"):"",
    Objects:button("+ New object","object","","primary"),
    World:button("+ New world","create","","primary")
  };
  page.innerHTML=`<div class="head"><h1>${esc(tab)}</h1>${titles[tab]||""}</div><div id="body" class="stack"></div>`;
  const body=$("#body");
  if(tab==="Characters"){
    characterBoard(body);
  }else if(tab==="Quests"){
    questBoard(body);
  }else if(tab==="Homes"){
    body.innerHTML=data.npcs.slice().sort((a,b)=>Number(!!b.proposal)-Number(!!a.proposal)).map(n=>`
      <article class="card row"><div><h3>${esc(n.name)}</h3><small>${esc(n.home?where(n.home):n.proposal?"Awaiting approval · "+n.proposal.name:n.status==="draft"?"Draft · Needs a home":"Released · No home")}</small></div>${homeButton(n)}</article>`).join("")||empty("Create a character first.");
  }else if(tab==="Items"){
    body.innerHTML=itemList().map(i=>itemCard(i)).join("")||empty("Place an individual object in a location, inventory or container.");
    for(const n of data.npcs.filter(x=>x.item_proposal)){
      const o=n.item_proposal;
      body.insertAdjacentHTML("afterbegin",`<article class="card row"><div><small>Suggested by ${esc(n.name)}</small><h3>${esc(o.name)}</h3></div>${button("Review suggestion","suggestion",n.id)}</article>`);
    }
  }else if(tab==="Map"){
    Atlas.mount(body,since=>request(base()+"movements?since="+since),data.world.experiment?.start);
  }else if(tab==="Activity"){
    activity(body);
  }else if(tab==="Chats"){
    showChats(body);
  }else if(tab==="Sessions"){
    if(selected)return showSession();
    body.innerHTML=field("filter","Find by participant or location","","search");
    body.insertAdjacentHTML("beforeend",data.sessions.slice().sort((a,b)=>b.updated.localeCompare(a.updated)).map(s=>`<article class="card row">
      <div><h3>${esc(sessionName(s))}</h3><small>${esc(when(s.updated))} · Round ${s.round} · ${esc(s.status)}</small></div>
      ${button("View session","session",s.id)}</article>`).join("")||empty("Sessions and transcripts will appear here."));
    $('[name=filter]').oninput=e=>body.querySelectorAll("article").forEach(a=>a.hidden=!a.textContent.toLowerCase().includes(e.target.value.toLowerCase()));
  }else if(tab==="Users"||tab==="Objects"){
    const users=tab==="Users";
    const managePlayers=users&&data.accounts_editable;
    body.dataset.accounts=JSON.stringify(data.accounts);
    const queue=managePlayers?data.accounts.pending.map(p=>`<article class="card row">
      <div><h3>${esc(p.name)}</h3><small>Awaiting approval</small></div>
      <div class="inline">${button("Approve","approvePlayer",p.id,"primary")}${button("Decline","declinePlayer",p.id)}</div></article>`).join(""):"";
    body.innerHTML=queue+((users?data.users:data.objects).map(o=>`<article class="card row">
      <div><h3>${esc(o.name)}</h3><small>${esc(users?data.accounts.status[o.id]+" · "+where(o.location)+" · "+quantities(o.inventory):o.description)}</small>${users?"":`<p class="hint">${esc(Object.keys(flags).filter(k=>o[k]??["portable","tradeable"].includes(k)).map(k=>flags[k]).join(" · "))} · Comfort ${esc(o.comfort||0)}</p>`}</div>
      <div class="inline">${managePlayers?button("Issue one-time password","resetPlayer",o.id):""}${users&&data.grant_enabled?button("Give item","grant",o.id,"primary"):""}${users&&data.trial_mode?"":(users?button("Move","move",o.id):"")+button(users?"Edit inventory":"Edit object",users?"inventory":"object",o.id)}</div></article>`).join("")||empty(users?"No approved players yet.":"Create an object before assigning it to an inventory."));
  }else if(tab==="World"){
    worldEditor(body,data.world);
  }else if(tab==="Model logs"){
    showModelLogs(body);
  }else{
    settings(body);
  }
}
const workloads={
  autonomous:"Autonomous turns, NPC conversations and wake decisions",
  memory:"Autonomous memories",
  chat:"Player conversations",
  chat_memory:"Player conversation memories",
  narrator:"World narrator",
  reflection:"Reflection during sleep",
  authoring:"Home proposals"
};
function routingForm(p,editable){
  const r=p.routing;
  function server(key,title){
    const target=r[key];
    return `<fieldset class="stack" data-modes="${key==="primary"?"single split":"split"}">
      <legend>${title}</legend>
      <label>Provider<select name="${key}_provider">${option("llama.cpp","llama.cpp",target.provider)}${option("ollama","Ollama",target.provider)}</select></label>
      ${field(key+"_endpoint","Endpoint",target.endpoint,"url",'required spellcheck="false" placeholder="http://127.0.0.1:18080"')}
      ${field(key+"_model","Model name or alias",target.model,"text",'required spellcheck="false"')}
    </fieldset>`;
  }
  return `<form class="card stack routing" data-form="providers">
    <div><h2>Model routing</h2><small>These settings apply to all worlds. Requests already running finish on their original server.</small></div>
    <fieldset class="stack" ${editable?"":"disabled"}>
      <label>Routing mode<select name="mode">
        ${option("legacy","App defaults and NPC overrides",r.mode)}
        ${option("single","Single server",r.mode)}
        ${option("split","Split by workload",r.mode)}
      </select></label>
      <fieldset class="stack" data-modes="legacy">
        <small>Each NPC can override the app defaults.</small>
        <div class="grid">${provider(p.provider)}${field("llama_model","llama.cpp model",p.llama_model)}${field("ollama_model","Ollama model",p.ollama_model)}</div>
      </fieldset>
      <small data-modes="single">All requests go to the primary server. For one GPU, run that server on the desired GPU. Fallback and NPC overrides are inactive.</small>
      <small data-modes="split">Choose a server for each workload. NPC overrides are inactive.</small>
      <small data-modes="single split">Use trusted server addresses only. Include the protocol and port, with no path. Prompts can include private conversations.</small>
      <div class="grid" data-modes="single split">${server("primary","Primary server")}${server("secondary","Secondary server")}</div>
      <fieldset class="stack" data-modes="split">
        <legend>Workloads</legend>
        <div class="grid">${Object.entries(workloads).map(([id,label])=>`<label>${label}<select name="route_${id}">${option("primary","Primary",r.routes[id])}${option("secondary","Secondary",r.routes[id])}</select></label>`).join("")}</div>
        ${check("fallback","Try the other server if the selected server is unavailable",r.fallback)}
        <small>Fallback can send a prompt to either server. It only applies before the model starts responding.</small>
      </fieldset>
    </fieldset>
    ${editable?`<div class="actions"><small id="draftStatus" role="status"></small>${submit("Save models")}</div>`:"<small>Model settings are read-only during this trial.</small>"}
  </form>`;
}

function routingPayload(fd,p){
  const r=p.routing;
  const mode=fd.get("mode");
  const server=key=>({
    provider:fd.get(key+"_provider"),
    endpoint:fd.get(key+"_endpoint").trim(),
    model:fd.get(key+"_model").trim()
  });
  return {
    provider:fd.get("provider")??p.provider,
    llama_model:fd.get("llama_model")??p.llama_model,
    ollama_model:fd.get("ollama_model")??p.ollama_model,
    routing:{
      mode,
      primary:mode==="legacy"?r.primary:server("primary"),
      secondary:mode==="split"?server("secondary"):r.secondary,
      routes:mode==="split"?Object.fromEntries(Object.keys(workloads).map(k=>[k,fd.get("route_"+k)])):r.routes,
      fallback:mode==="split"?fd.has("fallback"):r.fallback
    }
  };
}
function settings(body){
  body.innerHTML=routingForm(data.providers,data.routing_editable)+`
    <form method="post" class="card stack" data-form="password"><h2>Change password</h2>
      <div class="grid">${field("password","New administrator password","","password","required autocomplete=new-password")}${field("confirm","Repeat new password","","password","required autocomplete=new-password")}</div>${submit("Change password")}</form>`;
  const form=body.querySelector("form");
  function visibility(){
    for(const block of form.querySelectorAll("[data-modes]")){
      block.hidden=!block.dataset.modes.split(" ").includes(form.elements.mode.value);
      if(block.tagName==="FIELDSET")block.disabled=block.hidden;
    }
  }
  form.elements.mode.onchange=visibility;
  form.oninput=markDirty;
  visibility();
}

const metricFormat=new Intl.NumberFormat(undefined,{maximumFractionDigits:2});
const metric=(value,unit="")=>Number.isFinite(value)?metricFormat.format(value)+unit:"Unavailable";
const elapsed=value=>value>=1000?metric(value/1000," s"):metric(value," ms");
function logSummary(logs){
  const calls=logs.filter(l=>Number.isFinite(l.metrics?.request_bytes));
  if(!calls.length)return '<p class="card">No measured model requests yet.</p>';
  const successful=calls.filter(l=>l.status==="complete");
  const failed=calls.filter(l=>l.status==="failed").length;
  const cancelled=calls.filter(l=>l.status==="cancelled").length;
  function stat(label,key,format,percentile=false){
    const values=successful.map(l=>l.metrics[key]).filter(Number.isFinite);
    let value;
    if(values.length){
      value=percentile
        ?values.sort((a,b)=>a-b)[Math.ceil(values.length*.95)-1]
        :values.reduce((sum,n)=>sum+n,0)/values.length;
    }
    const count=values.length===1?"1 call":metric(values.length)+" calls";
    return `<div class="row"><small>${label} · ${count}</small><strong>${esc(format(value))}</strong></div>`;
  }
  const bytes=n=>metric(n," B");
  const group=(title,rows)=>`<section class="card stack"><strong class="eyebrow">${title}</strong>${rows.join("")}</section>`;
  return `<div class="stack">
    <div class="row"><h3>${metric(calls.length)} model requests</h3>
      <small>${metric(successful.length)} complete · ${metric(failed)} failed · ${metric(cancelled)} cancelled</small>
    </div>
    <div class="grid">
      ${group("Response time",[
        stat("Average elapsed","elapsed_ms",elapsed),
        stat("95th percentile","elapsed_ms",elapsed,true),
        stat("First text","first_content_ms",elapsed),
        stat("Provider time","provider_ms",elapsed)])}
      ${group("Tokens per call",[
        stat("Input","prompt_tokens",metric),
        stat("Cached","cached_tokens",metric),
        stat("Output","output_tokens",metric),
        stat("Generation","tokens_per_second",n=>metric(n," tokens/s"))])}
      ${group("Bytes per call",[
        stat("Request","request_bytes",bytes),
        stat("Response text","response_bytes",bytes),
        stat("Downloaded body","stream_bytes",bytes)])}
    </div>
    <small>World averages use completed calls with each measurement available. The 95th percentile is the time within which 95% of measured calls finished.${successful.some(l=>l.metrics.reconstructed)?" Older request sizes are estimates.":""}</small>
  </div>`;
}

function backendAttempts(log){
  if(!log.attempts?.length)return [log];
  return log.attempts.map((a,i)=>i===log.attempts.length-1?{...a,status:log.status}:a);
}
function backendSummary(logs){
  const groups=new Map();
  for(const log of logs){
    for(const a of backendAttempts(log)){
      if(!a.backend&&!Number.isFinite(a.metrics?.request_bytes))continue;
      const key=JSON.stringify([a.backend,a.provider,a.endpoint,a.model]);
      const id=a.backend?key:"legacy";
      if(!groups.has(id))groups.set(id,[]);
      groups.get(id).push(a);
    }
  }
  if(!groups.size)return "";
  const cards=[...groups.values()].sort((a,b)=>(a[0].backend||"zz").localeCompare(b[0].backend||"zz")).map(rows=>{
    const a=rows[0],ok=rows.filter(x=>x.status==="complete");
    const count=status=>rows.filter(x=>x.status===status).length;
    function average(label,key,format){
      const samples=ok.map(r=>r.metrics?.[key]).filter(Number.isFinite);
      const mean=samples.length?samples.reduce((sum,n)=>sum+n,0)/samples.length:undefined;
      return `<div class="row"><small>${label} · ${samples.length}</small><strong>${esc(format(mean))}</strong></div>`;
    }
    return `<article class="card stack">
      <div><strong class="eyebrow">${esc(a.backend||"Legacy · unmapped")}</strong>
      ${a.backend?`<h3>${esc(a.model)}</h3><small>${esc([a.provider,a.endpoint].filter(Boolean).join(" · "))}</small>`:""}</div>
      <small>${rows.length} ${rows.length===1?"attempt":"attempts"} · ${ok.length} complete · ${count("failed")} failed · ${count("cancelled")} cancelled</small>
      ${average("Average elapsed","elapsed_ms",elapsed)}
      ${average("First text","first_content_ms",elapsed)}
      ${average("Generation","tokens_per_second",n=>metric(n," tokens/s"))}
    </article>`;
  });
  return `<div class="stack"><h3>Server performance</h3>
    <small>All attempts in this world, including fallback. Averages use completed attempts with each measurement available. Filters below apply to the request list.</small>
    <div class="grid">${cards.join("")}</div></div>`;
}

function filterLogs(rows,status,server="all"){
  return rows.filter(row=>{
    if(status!=="all"&&!(status==="issues"?["failed","cancelled"].includes(row.status):row.status===status))return false;
    if(server==="all")return true;
    if(server==="fallback")return row.attempts?.length>1;
    return backendAttempts(row).some(a=>(a.backend||"legacy")===server);
  });
}

function showModelLogs(body){
  body.innerHTML=`<div id="log-summary"></div>
    <div class="grid"><label>Request status<select id="log-filter">
      <option value="all">All requests</option>
      <option value="issues">Failed or cancelled</option>
      <option value="failed">Failed only</option>
      <option value="cancelled">Cancelled only</option>
      <option value="complete">Completed only</option>
    </select></label><label>Server used<select id="backend-filter">
      <option value="all">All servers</option>
      <option value="primary">Primary</option>
      <option value="secondary">Secondary</option>
      <option value="fallback">Fallback attempted</option>
      <option value="legacy">Legacy · unmapped</option>
    </select></label></div><small id="log-count" role="status"></small>
    <div class="stack" id="log-list"></div><button id="older-logs" type="button">Show older entries</button>`;
  const summary=$("#log-summary"),list=$("#log-list"),more=$("#older-logs");
  const filter=$("#log-filter"),server=$("#backend-filter"),count=$("#log-count");
  const initial=location.hash.split("/")[1];
  if([...filter.options].some(o=>o.value===initial))filter.value=initial;
  filter.onchange=server.onchange=()=>{
    history.replaceState(null,"",location.pathname+location.search+"#logs"+(filter.value==="all"?"":"/"+filter.value));
    limit=50;
    refresh(true);
  };
  let limit=50, previous=-1;
  function refresh(force=false){
    if(!force&&previous===data.logs.length)return;
    if(!force&&(document.activeElement?.closest("#log-list")||(filter.value==="all"&&window.scrollY>100))){
      summary.innerHTML=logSummary(data.logs)+backendSummary(data.logs);
      return;
    }
    previous=data.logs.length;
    summary.innerHTML=logSummary(data.logs)+backendSummary(data.logs);
    const rows=filterLogs(data.logs,filter.value,server.value).reverse().sort((a,b)=>b.time.localeCompare(a.time));
    const visible=rows.slice(0,limit);
    count.textContent=rows.length?"Showing "+visible.length+" of "+rows.length+" matching entries":"No matching entries";
    const existing=new Map(Array.from(list.children,node=>[node.dataset.logId,node]));
    const fragment=document.createDocumentFragment();
    for(const entry of visible){
      let card=existing.get(entry.id);
      if(!card){
        const template=document.createElement("template");
        template.innerHTML=modelLogCard(entry);
        card=template.content.firstElementChild;
        card.dataset.logId=entry.id;
      }
      fragment.append(card);
    }
    list.replaceChildren(fragment);
    more.hidden=limit>=rows.length;
  }
  more.onclick=()=>{limit+=50;refresh(true)};
  summary.refresh=()=>refresh();
  refresh();
}

function modelLogTimes(l){
  const format=(value,timeZone)=>{
    if(!value||!Number.isFinite(Date.parse(value)))return "Unavailable";
    return new Date(value).toLocaleString(undefined,{timeZone,dateStyle:"medium",timeStyle:"long",hourCycle:"h23"});
  };
  const source=l.real_time_source==="provider"?" · provider timestamp":
    l.real_time_source==="saved"?" · approximate file save time":"";
  return `<div><small>World time · ${esc(format(l.world_time,data.world.timezone||"UTC"))}</small></div>
    <div><small>Real time · ${esc(format(l.real_time))}${source}</small></div>`;
}
function modelRoute(l){
  if(!l.backend&&!l.attempts?.length)return "<small>Legacy · unmapped</small>";
  const label=Object.hasOwn(workloads,l.workload)?workloads[l.workload]:l.workload;
  const attempts=backendAttempts(l);
  return `<div class="inline">${label?`<small>${esc(label)}</small>`:""}
    ${attempts.map((a,i)=>`<small><strong>${i?"Fallback · ":""}${esc([a.backend,a.status].filter(Boolean).join(" · "))}</strong> · ${esc([a.model,a.endpoint].filter(Boolean).join(" · "))}</small>`).join("")}</div>`;
}
function modelLogCard(l){
  const m=l.metrics;
  const stats=m?[
    ["Elapsed",elapsed(m.elapsed_ms)],["First text",elapsed(m.first_content_ms)],
    ["Input",metric(m.prompt_tokens," tokens")],["Output",metric(m.output_tokens," tokens")],
    ["Speed",metric(m.tokens_per_second," tokens/s")],
    [m.reconstructed?"Est. request":"Request",metric(m.request_bytes," B")],
    ["Response",metric(m.response_bytes," B")]
  ].filter(([,v])=>v!=="Unavailable").map(([label,v])=>`<small>${label} <strong>${esc(v)}</strong></small>`).join(""):"";
  return `<article class="card">
    <div class="row"><div><strong>${esc(passport(l.npc))}</strong>
      <br><small>${esc([l.purpose,l.status,l.id].filter(Boolean).join(" · "))}</small></div>
      ${button("Inspect","log",l.id)}</div>
    ${modelRoute(l)}
    ${modelLogTimes(l)}
    <div class="inline">${stats||"<small>Summary unavailable · Inspect for recorded details</small>"}</div>
  </article>`;
}
function modelMetrics(m){
  if(!m)return empty("Metrics unavailable for this exchange.");
  const groups=[
    ["Timing",[
      ["Elapsed",elapsed(m.elapsed_ms)],["First model text",elapsed(m.first_content_ms)],
      ["Provider time",elapsed(m.provider_ms)],["Prompt processing",elapsed(m.prompt_ms)],
      ["Generation",elapsed(m.generation_ms)],["Generation speed",metric(m.tokens_per_second," tokens/s")]
    ]],
    ["Tokens",[
      ["Input total",metric(m.prompt_tokens)],["Processed",metric(m.processed_tokens)],["Cached",metric(m.cached_tokens)],
      ["Output",metric(m.output_tokens)],["Output limit",metric(m.max_tokens)]
    ]],
    ["Transfer",[
      [m.reconstructed?"Request (estimated)":"Request",metric(m.request_bytes," B")],
      ["Saved response text",metric(m.response_bytes," B")],["Downloaded HTTP body",metric(m.stream_bytes," B")],
      ["HTTP status",Number.isFinite(m.http_status)?String(m.http_status):"Unavailable"]
    ]]
  ];
  return `${m.reconstructed?"<small>Reconstructed from the saved exchange. Request size is estimated.</small>":""}
    <div class="grid">${groups.map(([name,rows])=>`<section class="card">
      <h3>${name}</h3>${rows.map(([key,value])=>`<div class="row"><small>${key}</small><strong>${esc(value)}</strong></div>`).join("")}
    </section>`).join("")}</div>`;
}
function chatRoster(s){
  if(s.narrator||s.ambient||!s.messages?.length)return [];
  // In public rooms membership changes. Bystanders are not chat partners.
  const ids=new Set(s.room?[]:[...(s.npcs||[]),...(s.players||[])]);
  for(const m of s.messages){
    if(m.sender&&m.sender!=="system"&&m.sender!=="narrator")ids.add(m.sender);
  }
  return ids.size>=2?[...ids]:[];
}
function chatMatches(row,chosen,kind,query){
  if(!chosen.every(id=>row.ids.includes(id)))return false;
  if(kind==="pair"&&row.ids.length!==2||kind==="group"&&row.ids.length<3)return false;
  if(kind==="public"&&!row.s.public||kind==="private"&&row.s.public)return false;
  return !query||[row.names,row.s.location_name,row.s.topic,...row.s.messages.flatMap(m=>[m.name,m.speech,m.action])]
    .some(t=>t?.toLowerCase().includes(query));
}

function showChats(body){
  const clock=new Intl.DateTimeFormat("en-GB",{timeZone:data.world.timezone||"UTC",
    dateStyle:"medium",timeStyle:"short",hour12:false});
  const at=t=>t?clock.format(new Date(t)):"";
  body.innerHTML=`<section class="card stack" id="chat-filters">
    <div class="grid">
      ${field("chatQuery","Search messages, people or places","","search")}
      <label>Show<select id="chat-kind"><option value="">All chats</option><option value="pair">One-to-one</option><option value="group">Groups</option><option value="private">Private</option><option value="public">Public</option></select></label>
    </div>
    <div class="row"><strong>Include everyone selected</strong><button type="button" id="chat-clear">Clear filters</button></div>
    <div class="inline" id="chat-people"></div>
  </section>
  <div class="row"><strong id="chat-count"></strong><small>World time · ${esc(data.world.timezone||"UTC")}</small>
    <button id="chat-new" type="button" hidden>Show latest chats</button></div>
  <div id="chat-history" class="stack"></div><button id="chat-more" type="button">Older chats</button>`;
  const filters=$("#chat-filters"),query=$("[name=chatQuery]"),kind=$("#chat-kind");
  const history=$("#chat-history"),more=$("#chat-more"),latest=$("#chat-new");
  let limit=30,signature="",roster="";
  function update(poll=false){
    const chosen=[...filters.querySelectorAll("input:checked")].map(el=>el.value);
    const people=[...data.npcs,...data.users];
    const currentRoster=JSON.stringify(people.map(p=>[p.id,p.name]));
    if(currentRoster!==roster){
      roster=currentRoster;
      $("#chat-people").innerHTML=people.map(p=>`<label class="inline"><input type="checkbox" value="${esc(p.id)}" ${chosen.includes(p.id)?"checked":""}>${esc(p.name)}</label>`).join("");
    }
    const search=query.value.trim().toLowerCase();
    const rows=[];
    for(const s of data.sessions.slice().reverse()){
      const ids=chatRoster(s);
      if(!ids.length)continue;
      const names=ids.map(passport).join(" · ");
      const row={s,ids,names};
      if(chatMatches(row,chosen,kind.value,search))rows.push(row);
    }
    rows.sort((a,b)=>Date.parse(b.s.updated)-Date.parse(a.s.updated));
    const visible=rows.slice(0,limit);
    const current=JSON.stringify([roster,rows.length,visible.map(({s})=>[s.id,s.status,s.messages.length,s.updated,s.messages.at(-1)?.action])]);
    if(poll&&signature===current)return;
    if(poll&&(history.querySelector("details[open]")||history.getBoundingClientRect().top<0)){
      latest.hidden=false;return;
    }
    const opened=new Set([...history.querySelectorAll("details[open]")].map(el=>el.dataset.chat));
    signature=current;
    latest.hidden=true;
    $("#chat-count").textContent=rows.length+(rows.length===1?" conversation":" conversations");
    history.innerHTML=visible.map(({s,names})=>{
      const first=s.messages.find(m=>m.speech)?.speech||s.messages[0].action||"";
      return `<details data-chat="${esc(s.id)}" ${opened.has(s.id)?"open":""}>
        <summary><span>${esc(names)}</span>
          <small>${s.public?"Public":"Private"} · ${esc(s.location_name||data.world.name)} · ${esc(at(s.created))} · ${s.messages.length} ${s.messages.length===1?"entry":"entries"}${s.status==="open"?" · Open":""}</small>
          <span class="chat-preview">${esc(first.slice(0,160))}${first.length>160?"…":""}</span>
        </summary>
        <div class="stack">
          ${s.topic?`<p>${esc(s.topic)}</p>`:""}
          ${s.messages.map(m=>`<article class="chat-line">
            <div class="row"><strong>${esc(m.name||passport(m.sender))}</strong><small>${esc(at(m.time))}</small></div>
            ${m.speech?`<p>${esc(m.speech)}</p>`:""}
            ${m.action?`<p class="hint"><em>${esc(m.action)}</em></p>`:""}
          </article>`).join("")}
          ${s.error?empty(s.error):""}
        </div></details>`;
    }).join("")||empty("No conversations match. Try a different selection or clear the filters.");
    more.hidden=rows.length<=limit;
  }
  filters.oninput=()=>{limit=30;update()};
  $("#chat-clear").onclick=()=>{
    filters.querySelectorAll("input:checked").forEach(i=>i.checked=false);
    query.value=kind.value="";limit=30;update();
  };
  latest.onclick=()=>update();
  more.onclick=()=>{limit+=30;update()};
  history.refresh=()=>update(true);
  update();
}

function sessionName(s){
  const names=s.player_names||s.players?.map(passport)||[];
  return [s.public?"Public":"Private",names.join(", ")||s.username,s.narrator?"Narrator":"",...s.npcs.map(passport),s.location_name||data.world.name].filter(Boolean).join(" · ");
}
function showSession(){
  const s=data.sessions.find(o=>o.id===selected);
  if(!s){selected="";return render()}
  const controls=[button("← All sessions","back")];
  if(s.status==="open"){
    if(!s.username&&!s.narrator&&!s.room&&!s.ambient){
      if(s.running)controls.push(button("Pause","pause",s.id));
      else if(!s.busy)controls.push(button("Step","step",s.id),button("Run","run",s.id,"primary"));
    }
    if(s.busy)controls.push(button("Cancel turn","cancel",s.id));
    controls.push(button("End session","end",s.id,"danger"));
  }
  const lines=s.messages.map(m=>`<article class="card"><strong>${esc(m.name)}</strong> · <small>${esc(when(m.time))}</small><p><em>${esc(m.action)}</em></p><p>${esc(m.speech)}</p></article>`);
  for(const [id,text] of Object.entries(s.partial||{}))lines.push(empty(passport(id)+" · Draft · "+text));
  $("#body").innerHTML=`<div class="inline">${controls.join("")}</div><h2>${esc(sessionName(s))}</h2>
    <p>${s.running?"Running":s.busy?"Thinking…":esc(s.status)} · Round ${s.round}${s.username||s.narrator||s.public?"":" / "+s.max_rounds}${s.narrator?" · Narrated scene":" · Present NPCs · "+esc(s.active.map(passport).join(", ")||"None")}</p>
    ${s.public&&!s.room?empty("Players present here may observe this conversation in read-only mode."):""}
    ${s.error?empty(s.error):""}
    ${s.offers.map(o=>empty(passport(o.sender)+" → "+passport(o.target)+" · "+quantities(o.give)+" for "+quantities(o.want)+" · "+o.status)).join("")}
    ${lines.reverse().join("")||empty("This transcript is empty.")}`;
}

function popup(title,body,kind,id="",label="Save"){
  alertBox.hidden=true;
  modal.innerHTML=`<div class="head"><h2 id="modalTitle">${esc(title)}</h2>${button("Close","close")}</div>
    ${kind?`<form class="stack" data-form="${kind}" data-id="${esc(id)}">${body}<div class="actions">${submit(label)}</div></form>`:body}`;
  modal.showModal();
  modal.scrollTop=0;
}
const npcById=id=>data.npcs.find(n=>n.id===id);
const flags={portable:"Portable",tradeable:"Tradeable",container:"Container",writable:"Writable",consumable:"Consumable",unique:"Unique"};
const comfort=o=>field("comfort","Comfort · 0 to 100",o.comfort??0,"number","required min=0 max=100");
function attributes(o,keys=Object.keys(flags)){
  return comfort(o)+'<div class="inline">'+keys.map(k=>check(k,flags[k],o[k]??["portable","tradeable"].includes(k))).join("")+'</div>';
}
const itemList=()=>data.items||[];
const itemType=i=>data.objects.find(o=>o.id===i.type)||{};
const itemLabel=i=>[itemType(i).name,i.title,"#"+i.id.slice(-6),i.reward_for&&"Reserved for "+passport(i.reward_for)].filter(Boolean).join(" · ");
function holderName(holder){
  const [kind,key]=holder.split(":");
  if(kind==="place")return where(key);
  if(kind==="person")return passport(key);
  const target=itemList().find(i=>i.id===key);
  return target?itemLabel(target):key;
}
function itemCard(i,nested=false){
  const o=itemType(i);
  const contents=itemList().filter(c=>c.holder==="item:"+i.id);
  return `<article class="card stack"><div><h3>${esc(itemLabel(i))}</h3>
    <small>${esc(holderName(i.holder))} · ${esc(i.owner?"Owned by "+passport(i.owner):"Unowned")} · ${esc(i.visibility)}${o.container?(i.open?" · Open":" · Closed"):""}</small></div>
    ${i.entries?.length?details("Read entries · "+i.entries.length,i.entries.map(e=>`<div><small>${esc(e.name)} · ${esc(when(e.time))}</small><p>${esc(e.text)}</p></div>`).join("")):""}
    ${o.container?details("Contents · "+contents.length,contents.map(c=>nested?itemCard(c,true):esc(itemLabel(c))).join("<br>")||"Empty"):""}</article>`;
}
const possessions=holder=>itemList().filter(i=>i.holder===holder).map(i=>itemCard(i,true)).join("")||empty("No individual items.");
function uniquePlace(){
  return '<label>Initial placement · unique objects only<select name="initial">'+
    data.quest_options.places.map(p=>option("place:"+p.id,p.name)).join("")+
    data.quest_options.people.map(p=>option("person:"+p.id,p.name)).join("")+
    itemList().filter(i=>itemType(i).container).map(i=>option("item:"+i.id,itemLabel(i))).join("")+
    '</select></label><small>Unique creates one permanent, non-consumable copy here.</small>';
}
function itemEditor(){
  if(!data.objects.length)throw Error("Define an object type under Objects first.");
  const people=[...data.npcs,...data.users];
  popup("Place an item",`
    <label>Object type<select name="type">${data.objects.map(o=>option(o.id,o.name)).join("")}</select></label>
    ${field("quantity","Quantity",1,"number","required min=1 max=1000 step=1 inputmode=numeric")}
    ${field("title","Individual title · optional","","text","maxlength=200")}
    <label>Place in<select name="holder">
      <optgroup label="Locations">${option("place:",data.world.name)}${ordered(data.world.locations).map(l=>option("place:"+l.id,where(l.id))).join("")}</optgroup>
      <optgroup label="Inventories">${people.map(p=>option("person:"+p.id,p.name)).join("")}</optgroup>
      <optgroup label="Containers">${itemList().filter(i=>itemType(i).container).map(i=>option("item:"+i.id,itemLabel(i)+" · "+holderName(i.holder))).join("")}</optgroup>
    </select></label>
    <label>Owner<select name="owner">${option("","Unowned")}${people.map(p=>option(p.id,p.name)).join("")}</select></label>
    <label>Visibility<select name="visibility">${option("visible","Visible")}${option("hidden","Hidden")}${option("private","Private to owner")}</select></label>
    ${field("text","Initial writing","","area","maxlength=16000")}`,"items","","Place item");
  const {type,holder,owner,text,quantity}=modal.querySelector("form").elements;
  function update(){
    const o=data.objects.find(o=>o.id===type.value);
    quantity.max=o.unique?1:1000;
    quantity.readOnly=!!o.unique;
    if(o.unique)quantity.value=1;
    for(const g of holder.querySelectorAll("optgroup:not(:first-child)"))g.disabled=o.portable===false;
    if(o.portable===false&&!holder.value.startsWith("place:"))holder.value="place:";
    const [scope,key]=holder.value.split(":");
    const inherited=scope==="person"?key:scope==="item"?itemList().find(i=>i.id===key)?.owner:"";
    if(inherited||owner.disabled)owner.value=inherited||"";
    owner.disabled=!!inherited;
    text.disabled=!o.writable;
    text.parentElement.hidden=text.disabled;
  }
  type.onchange=holder.onchange=update;
  update();
}
const rhythms={
  sleepless:["No sleep","Never gains fatigue or needs sleep. Applying this ends any current sleep or rest."],
  flexible:["Flexible","The character chooses when to sleep and when to wake."],
  morning:["Early bird","Prefers to wake early and sleep earlier in the evening."],
  evening:["Night owl","Prefers to wake later and stay up into the night."],
  daylight:["Daylight only","Can be awake from sunrise until sunset. Darkness forces sleep."],
  nocturnal:["Nocturnal","Can be awake from sunset until sunrise, including dusk and dawn. Daylight forces sleep."],
  cycle:["Extended cycle","The active interval starts when applied to an awake character. Short rests count as active time. At the limit the body requires sleep. After the minimum sleep time, the character decides whether to wake."]
};
function rhythmLine(n){
  const r=n.rhythm||{};
  if(r.kind==="sleepless")return "No sleep · Never fatigued";
  return (rhythms[r.kind]||rhythms.flexible)[0]+" · "+(r.awake_hours??20)+" h awake / "+(r.sleep_hours??8)+" h sleep";
}
function sleepTime(at){
  if(!at)return "";
  return new Date(at).toLocaleString(undefined,{timeZone:data.world.timezone||"UTC",dateStyle:"medium",timeStyle:"short",hourCycle:"h23"});
}
function conditionLine(n){
  const c=n.condition||{};
  const next=c.wake_at?(c.state==="resting"?"Rest ends ":"Next wake check ")+sleepTime(c.next_allowed_check||c.wake_at):"";
  return [c.state||"awake",Math.round(c.fatigue||0)+"% fatigue",next,c.wake_reason].filter(Boolean).join(" · ");
}
function phaseLabel(sky){
  if(!sky)return "";
  const name={day:"Day",dusk:"Dusk",night:"Night",dawn:"Dawn"}[sky.phase];
  return [name,"Sunrise "+sky.sunrise,"Sunset "+sky.sunset].join(" · ");
}
function lightSegments(sunrise,sunset,twilight){
  function minutes(value){
    if(!/^([01]\d|2[0-3]):[0-5]\d$/.test(value))throw Error("Choose both sunrise and sunset.");
    return Number(value.slice(0,2))*60+Number(value.slice(3));
  }
  const rise=minutes(sunrise),set=minutes(sunset),day=(1440+set-rise)%1440;
  if(!day)throw Error("Sunrise and sunset must differ.");
  if(!Number.isInteger(twilight)||twilight<0||twilight>180)throw Error("Use 0–180 whole minutes of twilight.");
  if(2*twilight>=1440-day)throw Error("Shorten twilight so there is time for night between dusk and dawn.");
  // Sort on the local clock so daylight or twilight can cross midnight.
  const cuts=[0,rise,set,(set+twilight)%1440,(rise+1440-twilight)%1440,1440].sort((a,b)=>a-b);
  const parts=[];
  for(let i=1;i<cuts.length;i++){
    const start=cuts[i-1],span=cuts[i]-start;
    if(!span)continue;
    const elapsed=(start-rise+1440)%1440;
    const phase=elapsed<day?"day":elapsed<day+twilight?"dusk":elapsed>=1440-twilight?"dawn":"night";
    parts.push({phase,minutes:span});
  }
  return parts;
}
function daylightEditor(){
  const cfg=data.world.daylight||{sunrise:"06:00",sunset:"18:00",twilight:60};
  const edit=data.rhythm_editable;
  popup("Daylight · "+data.world.name,`<fieldset class="stack cycle-editor" ${edit?"":"disabled"}>
    <small>World time · ${esc(data.world.timezone)} · Applies to everyone in this world.</small>
    <div class="light-preview" aria-live="polite"></div>
    <div class="cycle-pair">
      ${field("sunrise","Sunrise",cfg.sunrise,"time","required step=60")}
      ${field("sunset","Sunset",cfg.sunset,"time","required step=60")}
    </div>
    ${field("twilight","Twilight · minutes per transition",cfg.twilight,"number","required min=0 max=180 step=1")}
    <small>Dusk begins at sunset. Dawn ends at sunrise. Use zero for direct transitions between day and night.</small>
  </fieldset>`,edit?"daylight":null,"","Save daylight");
  const box=modal.querySelector(".cycle-editor"),preview=box.querySelector(".light-preview");
  function draw(){
    const {sunrise,sunset,twilight}=box.elements;
    twilight.setCustomValidity("");
    try{
      const parts=lightSegments(sunrise.value,sunset.value,twilight.valueAsNumber);
      const legend=["day","dusk","night","dawn"].map(phase=>{
        const duration=parts.filter(s=>s.phase===phase).reduce((total,s)=>total+s.minutes,0);
        const label=[duration>=60?Math.floor(duration/60)+"h":"",duration%60?duration%60+"m":""].filter(Boolean).join(" ");
        return duration?`<span><i class="light-${phase}"></i>${phase} · ${label}</span>`:"";
      }).join("");
      preview.innerHTML=`<div class="light-strip" aria-hidden="true">${parts.map(s=>`<i class="light-${s.phase}" style="flex:${s.minutes}"></i>`).join("")}</div>
        <div class="light-hours"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>
        <div class="light-legend">${legend}</div>`;
    }catch(error){
      twilight.setCustomValidity(error.message);
      preview.textContent=error.message;
    }
  }
  box.oninput=draw;
  draw();
}
const workDays=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
function workplaceEditor(n){
  const edit=data.grant_enabled;
  const sites=data.world.locations.filter(l=>!ancestry(data.world.locations,l.id).some(a=>a.home_owner));
  popup(n.name+" · Workplaces",`<fieldset class="stack" ${edit?"":"disabled"}>
    <p>Use local time in ${esc(data.world.timezone)}. Select the days each shift starts. An earlier end time means the following day.</p>
    <p>Characters decide when to commute. Required shifts restrict leaving once present, except during breaks or permitted work travel. Sleep and appointments still apply.</p>
    <p>Visitors see posted hours, breaks and facilities. Duties are private.</p>
    <div id="work-shifts" class="stack"></div><button type="button">Add shift</button>
    </fieldset>`,edit?"workplaces":null,n.id,"Save shifts");
  repeatRows($("#work-shifts"),r=>`
    ${locationSelect(sites,r.location,"","location","Workplace")}
    <div class="inline">${workDays.map((day,i)=>check(day,day,!r.days||r.days.includes(i))).join("")}</div>
    <div class="grid">${field("start","Start",r.start??"09:00","time","required")}${field("end","End",r.end??"17:00","time","required")}
    ${field("break_start","Break starts",r.break_start,"time")}${field("break_end","Break ends",r.break_end,"time")}</div>
    ${check("required","Required shift",r.required??true)}
    ${check("travel","Allow travel during work",r.travel)}
    ${field("duties","Duties",r.duties,"area","maxlength=400")}
    ${field("facilities","Public facilities",r.facilities,"area","maxlength=200")}
  `,n.workplaces);
}
function workPayload(id){
  const workplaces=rowsValue($("#work-shifts"),{}).map(row=>{
    row.days=workDays.flatMap((day,i)=>row[day]?[i]:[]);
    for(const day of workDays)delete row[day];
    return row;
  });
  return {id,previous:npcById(id).workplaces||[],workplaces};
}

function rhythmEditor(n){
  const r=n.rhythm||{},edit=data.rhythm_editable;
  popup(n.name+" · Sleep rhythm",`<fieldset class="stack cycle-editor" ${edit?"":"disabled"}>
    <small>${esc(phaseLabel(data.character_board.sky))}</small>
    <label>Pattern<select name="kind">${Object.entries(rhythms).map(([id,[label]])=>option(id,label,r.kind||"flexible")).join("")}</select></label>
    <p id="pattern-note"></p>
    <div class="cycle-pair">
      ${field("awake_hours","Awake hours",r.awake_hours??20,"number","required min=1 max=240 step=0.5")}
      ${field("sleep_hours","Sleep hours",r.sleep_hours??8,"number","required min=1 max=168 step=0.5")}
    </div>
    <small>Hours to exhaustion from full energy and hours to recover from exhaustion. Comfort can speed recovery.</small>
    <div class="inline"><button type="button" id="long-cycle">Try 72 h awake / 16 h asleep</button><button type="button" id="default-cycle">Reset to flexible</button></div>
    <label>Personal preferences · optional<textarea name="preference" maxlength="300" placeholder="I like to rise before the fishing boats return.">${esc(r.preference)}</textarea></label>
    <small>The character considers these preferences when deciding whether to sleep or wake up.</small>
  </fieldset>`,edit?"rhythm":null,n.id,"Save rhythm");
  const {kind,awake_hours,sleep_hours}=modal.querySelector("fieldset").elements;
  function explain(){
    $("#pattern-note").textContent=rhythms[kind.value][1];
    const pair=awake_hours.closest(".cycle-pair");
    pair.hidden=pair.nextElementSibling.hidden=kind.value==="sleepless";
  }
  function preset(type,awake,asleep){
    kind.value=type;awake_hours.value=awake;sleep_hours.value=asleep;explain();
  }
  $("#long-cycle").onclick=()=>preset("cycle",72,16);
  $("#default-cycle").onclick=()=>preset("flexible",20,8);
  kind.onchange=explain;
  explain();
}
function sleepRecord(h){
  const checks=(h.wake_checks||[]).map(c=>`<li>
    <small>${esc(sleepTime(c.at))}</small> · <strong>${c.rise?"Chose to wake":"Chose to keep sleeping"}</strong>
    ${c.reason?`<p>${esc(c.reason)}</p>`:""}
    ${!c.rise&&c.wake_at?`<small>Planned check · ${esc(sleepTime(c.wake_at))}</small>`:""}
  </li>`).join("");
  const cause=h.cause||(h.forced?"Exhaustion":"");
  return `<article class="card sleep-record"><strong>${esc([h.state,cause,h.ended_by,h.interrupted?"Interrupted":""].filter(Boolean).join(" · "))}</strong>
    <p>${esc(where(h.location))} · Comfort ${esc(h.comfort)}</p>
    <small>${esc(sleepTime(h.start))}${h.end?" → "+esc(sleepTime(h.end)):" · In progress"}</small>
    ${h.wake_at?`<p>Original ${h.state==="sleeping"?"wake check":"rest end"} · ${esc(sleepTime(h.wake_at))}</p>`:""}
    ${h.wake_reason?`<p>${esc(h.wake_reason)}</p>`:""}
    ${checks?`<ol>${checks}</ol>`:""}</article>`;
}
function showCondition(n){
  const history=(n.sleep_history||[]).slice().reverse().map(sleepRecord).join("");
  popup(n.name+" · Condition",`<div class="stack"><p>${esc(conditionLine(n))}</p>
    <div class="inline">${n.rhythm?.kind==="sleepless"?"No sleep required":(n.condition?.state||"awake")==="awake"?button("Rest","rest",n.id)+(n.rhythm?.kind==="cycle"?"":button("Sleep","sleep",n.id)):n.condition.state==="resting"?button("Finish resting","rise",n.id):""}
    ${n.condition?.state==="sleeping"?button("Reflect on memories","reflect",n.id):""}</div>
    <h3>Sleep history</h3><small>World time · ${esc(data.world.timezone||"UTC")}</small>${history||empty("No recorded sleep yet.")}</div>`);
}
const siteOptions=()=>data.world.locations.filter(l=>!ancestry(data.world.locations,l.id).some(a=>a.vehicle||a.home_owner));
const homeButton=n=>button(n.home?"View home":n.proposal?"Review proposal":"Design home","home",n.id,n.proposal?"primary":"");
function homeEditor(n,p=n.proposal){
  if(n.home)return popup(where(n.home),`<div class="stack"><p>${esc(data.world.locations.find(l=>l.id===n.home)?.description)}</p>${possessions("place:"+n.home)}</div>`);
  const site=locationSelect(siteOptions(),p?.parent??(siteOptions().some(l=>l.id===n.location)?n.location:""),data.world.name,"parent","Home location");
  if(!p)return popup(n.name+" · Design home",site+"<p>The model will suggest a home and furnishings. You can edit the proposal before approval.</p>","propose",n.id,"Generate proposal");
  popup(n.name+" · Review home",`
    <small>Changes are applied on approval. Closing this editor discards unsaved edits.</small>
    <div class="inline">${button("Regenerate all","regenerate",n.id)}${button("Reject","reject",n.id,"danger")}</div>
    ${site}${nameField(p.name)}${field("description","Description",p.description,"area")}${field("environment","Environment",p.environment,"area")}
    ${button("Regenerate description","description",n.id)}
    <div class="row"><h3>Furnishings</h3>${button("Regenerate furnishings","items",n.id)}</div>
    <small>Include 1–20 rows and up to 100 items. Approval creates any new types and places all items in the home.</small>
    <div class="stack" id="furniture"></div><button type="button">+ Add furnishing</button>`,"approve",n.id,n.status==="draft"?"Approve home and release character":"Approve home");
  repeatRows($("#furniture"),o=>`
    <label>Object type<select name="type">${option("","Create new type",o.type)}${data.objects.map(x=>option(x.id,x.name,o.type)).join("")}</select></label>
    <div class="stack newType">${nameField(o.name)}${field("description","Description",o.description,"area")}${attributes(o,["portable","container","writable"])}</div>
    ${field("quantity","Quantity",o.quantity??1,"number","min=1 max=100 required")}`,p.items);
  function toggleType(s){
    const fields=s.closest(".subrow").querySelector(".newType");
    fields.hidden=!!s.value;
    for(const input of fields.querySelectorAll("input,textarea"))input.disabled=fields.hidden;
  }
  for(const s of $("#furniture").querySelectorAll("select"))toggleType(s);
  $("#furniture").onchange=e=>{if(e.target.name==="type")toggleType(e.target)};
}
function proposalValue(){
  const form=modal.querySelector("form");
  const p={items:rowsValue($("#furniture"),{})};
  for(const k of ["parent","name","description","environment"])p[k]=form.querySelector('[name="'+k+'"]').value.trim();
  return p;
}
async function generateHome(id,parent,part=""){
  const before=part?proposalValue():null;
  await checkProposal(id);
  toast("Designing a home…");
  modal.querySelector("form").inert=true;
  try{await request(base()+"propose",{id,parent,...(part?{part}:{})})}
  finally{if(modal.querySelector("form"))modal.querySelector("form").inert=false}
  await load();
  const n=npcById(id);
  if(!n.proposal)throw Error("Proposal unavailable. Refresh to see the latest home.");
  const p={...n.proposal};
  if(part==="description")p.items=before.items;
  if(part==="items")Object.assign(p,{name:before.name,description:before.description,environment:before.environment});
  homeEditor(n,p);
}
function inventory(inv={},id){
  return (data.objects.filter(o=>inv[o.id]||(!o.unique&&o.portable!==false)).map(o=>field("item-"+o.id,esc(o.name),inv[o.id]||0,"number","min=0 step=1 required")).join("")||empty("Define stackable object types in Objects."))+
    (id?details("Individual items",possessions("person:"+id)):"");
}
function holdings(n){
  const all=itemList(),byId=new Map(all.map(i=>[i.id,i]));
  const carried=[],elsewhere=[];
  const stacks=Object.entries(n.inventory||{}).filter(([,qty])=>qty>0);
  for(const item of all){
    let holder=item.holder;
    const containers=[],seen=new Set([item.id]);
    while(holder.startsWith("item:")){
      const parent=byId.get(holder.slice(5));
      if(!parent||seen.has(parent.id))break;
      seen.add(parent.id);
      containers.unshift(parent);
      holder=parent.holder;
    }
    const row={item,holder,containers};
    if(holder==="person:"+n.id)carried.push(row);
    else if(item.owner===n.id)elsewhere.push(row);
  }
  return {stacks,carried,elsewhere,count:stacks.reduce((sum,[,qty])=>sum+qty,0)+carried.length};
}

function inspectHoldings(n){
  const {stacks,carried,elsewhere,count}=holdings(n);
  const objectName=id=>data.objects.find(o=>o.id===id)?.name||id;
  function showItem({item,holder,containers}){
    const type=itemType(item);
    const root=holder.startsWith("place:")?eventPlace(holder.slice(6)):holderName(holder);
    const path=[root,...containers.map(itemLabel)].join(" › ");
    return `<article class="card stack"><strong>${esc(itemLabel(item))}</strong>
      <small>Held at · ${esc(path)}</small>
      <small>${item.owner?"Owned by "+esc(passport(item.owner)):"Unowned"} · ${esc(item.visibility)}${type.container?(item.open?" · Open":" · Closed"):""}</small>
      ${type.description?`<p class="record-note">${esc(type.description)}</p>`:""}
      ${item.entries?.length?details("Read entries · "+item.entries.length,item.entries.map(e=>`<div><small>${esc(e.name)} · ${esc(when(e.time))}</small><p class="record-note">${esc(e.text)}</p></div>`).join("")):""}
    </article>`;
  }
  const trades=data.sessions.flatMap(s=>s.offers||[]).filter(o=>o.status==="accepted"&&[o.target,o.sender].includes(n.id))
    .sort((a,b)=>Date.parse(b.time)-Date.parse(a.time));
  popup(n.name+" · Inventory",`<div class="stack">
    <strong class="eyebrow">Carried · ${count}</strong>
    <small>Includes individual items inside carried containers.</small>
    ${stacks.map(([id,qty])=>`<div class="card row"><strong>${esc(objectName(id))}</strong><span>× ${esc(qty)}</span></div>`).join("")}
    ${carried.map(showItem).join("")}
    ${count?"":empty("Nothing carried.")}
    <strong class="eyebrow">Owned elsewhere · ${elsewhere.length}</strong>
    ${elsewhere.map(showItem).join("")||empty("No other owned items.")}
    ${trades.length?details("Accepted offers · "+trades.length,trades.map(o=>{
      const received=n.id===o.target;
      return `<div><strong>${esc(passport(received?o.sender:o.target))}</strong>
        <p>Received · ${esc(quantities(received?o.give:o.want)||"Nothing")}</p>
        <p>Gave · ${esc(quantities(received?o.want:o.give)||"Nothing")}</p>
        <small>Offered ${esc(when(o.time))}</small></div>`;
    }).join("")):""}
  </div>`);
}

function characterLinks(n){
  const count=(label,value,cmd)=>`<button type="button" data-cmd="${cmd}" data-id="${esc(n.id)}" aria-label="${esc(n.name)} · ${label} · ${value}"><strong>${value}</strong>${label}</button>`;
  return `<div class="character-links">
    ${count("Appointments",n.schedule?.length||0,"appointments")}
    ${count("Memories",n.memories?.length||0,"memories")}
    ${count("Relationships",Object.keys(n.relationships||{}).length,"relationships")}
    ${count("Inventory",holdings(n).count,"holdings")}
  </div>`;
}
function characterDetails(n,section){
  const zone=data.world.timezone||"UTC";
  const at=t=>t?new Date(t).toLocaleString(undefined,{timeZone:zone,dateStyle:"medium",timeStyle:"short"}):"";
  const note=text=>`<p class="record-note">${esc(text)}</p>`;
  const group=ids=>(ids||[]).map(passport).join(", ");
  const card=(title,body)=>`<article class="card stack"><strong>${esc(title)}</strong>${body}</article>`;
  let content;
  if(section==="appointments"){
    content=(n.schedule||[]).slice().sort((a,b)=>(a.date+a.time).localeCompare(b.date+b.time)).map(a=>{
      const duration=[Math.floor(a.minutes/60)?Math.floor(a.minutes/60)+" h":"",a.minutes%60?a.minutes%60+" min":""].filter(Boolean).join(" ");
      return card(eventPlace(a.location),`<div class="row"><span>${esc(a.date||"Daily")} · ${esc(a.time)} · ${esc(duration)}</span>
        <span class="tag ${a.mandatory?"busy":""}">${a.mandatory?"Mandatory":"Flexible"}</span></div>`);
    }).join("")||empty("No appointments scheduled.");
  }else if(section==="memories"){
    const logs=new Set(data.logs.map(l=>l.id));
    const memory=m=>card([at(m.time),m.kind||"Unverified",m.source,m.person&&passport(m.person)].filter(Boolean).join(" · "),
      note(m.text)+(m.participants?.length?`<small>Participants · ${esc(group(m.participants))}</small>`:"")+
      (logs.has(m.source_log)?button("Memory decision","log",m.source_log):""));
    const important=Object.entries(n.important||{}).flatMap(([id,notes])=>notes.map(t=>card(passport(id),note(t))));
    const collections=[
      ["Foundational",n.foundational?[note(n.foundational)]:[]],
      ["Permanent · admin only",(n.permanent||[]).map(note)],
      ["Important memories",important],
      ["Archive",(n.archive||[]).slice().reverse().map(memory)]
    ];
    content=`<small>The card counts acquired memories. ${n.private?"Recall is restricted to the same participants.":""}</small>`+
      collections.filter(([,items])=>items.length).map(([label,items])=>details(label+" · "+items.length,items.join(""))).join("")+
      `<h3>Acquired · ${n.memories.length}</h3>`+
      (n.memories.slice().reverse().map(memory).join("")||empty("No acquired memories yet."));
  }else{
    content=Object.entries(n.relationships||{}).map(([id,text])=>{
      const person=npcById(id)?"NPC":data.users.some(u=>u.id===id)?"Player":"Former participant";
      const contact=n.contacts?.[id];
      const references=n.relationship_groups?.[id];
      const raw=/^[a-f0-9]{24}(:[a-f0-9]{24})*$/.test(text);
      return card(passport(id)+" · "+person,
        (raw?"<small>No relationship description was saved.</small>"+details("Stored identifiers",note(text)):note(text))+
        (contact?`<small>Last contact · ${esc(at(contact))}</small>`:"")+
        (references?.length?`<small>Recorded with · ${esc(group(references))}</small>`:"")+
        (n.important?.[id]?.length?details("Important memories",n.important[id].map(note).join("")):""));
    }).join("")||empty("No relationships recorded.");
  }
  popup(n.name+" · "+section[0].toUpperCase()+section.slice(1),`<div class="stack"><small>World time · ${esc(zone)}</small>${content}</div>`);
}

function npcEditor(n={}){
  const people=[...data.npcs.filter(p=>p.id!==n.id),...data.users];
  const relations=people.map(o=>field("rel-"+o.id,esc(o.name)+(data.users.includes(o)?" · User":" · NPC"),n.relationships?.[o.id])).join("");
  const memories=(n.memories||[]).map((m,i)=>`<div>${field("memo-"+i,esc(when(m.time))+" · "+esc(m.kind||"unverified")+" · "+esc(m.source||"legacy")+" · "+esc((m.participants||[]).map(passport).join(", ")),m.text,"area")}<small>Session ${esc(m.session)}</small></div>`).join("");
  popup(n.id?"Edit character":"New character",`
    ${!n.id?"<small>New characters begin as drafts. Approve a home under Homes to release the character for chat.</small>":""}
    ${nameField(n.name)}
    ${!n.id?check("sleepless","Does not require sleep",false):""}
    ${field("description","Public description",n.description,"area")}
    <label>Portrait<select id="portrait">
      ${n.portrait?option(n.portrait,"Keep current portrait",n.portrait):""}
      ${[1,2,3].map(i=>option("/static/portraits/"+i+".svg","Portrait "+i)).join("")}
    </select></label>
    <div class="inline card"><img id="preview" alt="Portrait preview" src="${esc(n.portrait||"/static/portraits/1.svg")}">
      <label>Or upload a portrait<input type="file" id="file" accept="image/jpeg,image/png,image/webp"></label></div>
    ${locationSelect(data.world.locations,n.location,data.world.name)}
    <section class="card stack">
      <h3>Appointments</h3>
      <small>Use local world time. Mandatory appointments place the character automatically.</small>
      <div class="stack" id="schedule"></div>
      <button type="button">+ Add appointment</button>
    </section>
    ${field("personality","Personality",n.personality,"area")}
    ${field("backstory","Backstory",n.backstory,"area")}
    ${field("goals","Goals",n.goals,"area")}
    ${field("knowledge","Knowledge",n.knowledge,"area")}
    ${field("rules","Character rules",n.rules,"area")}
    <label class="inline"><input name="private" type="checkbox" ${n.private?"checked":""}>Restrict memory recall to the same participants</label>
    ${field("foundational","Foundational memories",n.foundational,"area")}
    ${details("Permanent memories · "+(n.permanent?.length||0),'<small>Only administrators can change these memories.</small><div class="stack" id="permanent"></div><button type="button">+ Add memory</button>')}
    ${details("Important memories","<small>Up to five notes per person.</small>"+(people.length?'<div class="stack" id="important"></div><button type="button">+ Add note</button>':"Add another person first."))}
    ${details("Memory archive · "+(n.archive?.length||0),(n.archive||[]).map(m=>`<div><small>${esc(when(m.time))} · ${esc(m.kind||"Memory")}</small><p>${esc(m.text)}</p></div>`).join("")||"No archived memories.")}
    ${details("Sleep during travel",check("wakeable","Accept wake requests while in transit",n.wakeable)+locationSelect(data.world.locations.filter(l=>ancestry(data.world.locations,l.id).some(a=>a.vehicle)),n.berth,"Current position","berth","Preferred berth"))}
    ${details("Acquired memories · "+(n.memories?.length||0),memories?`<small>Clear the text to remove a memory when saving.</small>${memories}`:empty("No acquired memories yet."))}
    ${details("Relationships",relations||empty("Add another character or user to create relationships."))}
    ${details("Inventory",inventory(n.inventory,n.id))}
    ${details(data.providers?.routing && data.providers.routing.mode!=="legacy"?"Model override · inactive in this routing mode":"Model override",provider(n.provider,true)+field("model","Model name · leave blank for default",n.model))}
  `,"npcs",n.id,"Save character");
  repeatRows($("#permanent"),m=>field("permanentText","Memory",m.note,"area","maxlength=4000"),(n.permanent||[]).map(note=>({note})));
  if($("#important"))repeatRows($("#important"),m=>`<input type="hidden" name="sourceNote" value="${m.index??""}"><label>Person<select ${m.index!=null?"disabled":""} name="person">${people.map(p=>option(p.id,p.name,m.person)).join("")}</select></label>`+field("note","Note",m.note,"area","maxlength=2000"),
    Object.entries(n.important||{}).flatMap(([person,notes])=>notes.map((note,index)=>({person,note,index}))));
  repeatRows($("#schedule"),scheduleLine,n.schedule);
  $("#portrait").onchange=()=>{
    $("#file").value="";
    $("#preview").src=$("#portrait").value;
  };
  $("#file").onchange=async()=>{
    try{
      const file=$("#file").files[0];
      if(!file)return $("#portrait").onchange();
      const image=await createImageBitmap(file);
      const canvas=document.createElement("canvas");
      const scale=Math.min(1,640/Math.max(image.width,image.height));
      canvas.width=Math.max(1,Math.round(image.width*scale));
      canvas.height=Math.max(1,Math.round(image.height*scale));
      canvas.getContext("2d").drawImage(image,0,0,canvas.width,canvas.height);
      image.close();
      if($("#file")?.files[0]===file)$("#preview").src=canvas.toDataURL("image/jpeg",.88);
    }catch{toast("Invalid portrait. Choose a JPEG, PNG or WebP file.",true)}
  };
}
async function command(cmd,id){
  if(tab==="Characters"&&["actorQuests","appointments","memories","relationships","npc","home","move","condition","rhythm","workplaces","daylight"].includes(cmd)){
    data=await request(base()+"state");
    if(id&&!npcById(id))return load();
  }
  switch(cmd){
    case "quest":return editQuest();
    case "actorQuests":return showCharacterQuests(npcById(id));
    case "actorHistory":{
      tab="Activity";selected="";
      history.replaceState(null,"",location.pathname+location.search+"#activity");
      await load();
      const filters=$("#timeline-filters");
      for(const check of filters.querySelectorAll("input[name=actor]"))check.checked=check.value===id;
      filters.onchange();
      filters.open=false;
      $("#timeline h2").textContent=passport(id)+" · Action history";
      filters.addEventListener("change",()=>$("#timeline h2").textContent="Activity timeline",{once:true});
      $("#timeline-reset").addEventListener("click",()=>$("#timeline h2").textContent="Activity timeline",{once:true});
      $("#timeline").scrollIntoView({block:"start"});
      return;
    }
    case "placeItem":return itemEditor();
    case "home":return homeEditor(npcById(id));
    case "regenerate":case "description":case "items":
      if(confirm("Replace "+(cmd==="regenerate"?"the entire proposal":"the current "+cmd)+" with a new model suggestion?"))
        await generateHome(id,$("dialog [name=parent]").value,cmd==="regenerate"?"":cmd);
      return;
    case "reject":
      if(!confirm("Discard the proposed home and all its furnishings?"))return;
      await checkProposal(id);
      await request(base()+"reject",{id});
      modal.close();
      return load();
    case "workplaces":return workplaceEditor(npcById(id));
    case "rhythm":return rhythmEditor(npcById(id));
    case "daylight":return daylightEditor();
    case "condition":return showCondition(npcById(id));
    case "rest":case "sleep":case "rise":case "reflect":
      await request(base()+(cmd==="reflect"?"reflect":"condition"),{id,mode:cmd});
      await load();
      return showCondition(npcById(id));
    case "move":return placement(id);
    case "depart":
      if(!confirm("Start this journey now with everyone aboard?"))return;
      await request(base()+"depart",{route:id});
      return load();
    case "think":
      toast("Requesting an autonomous turn…");
      await request(base()+"think",{});
      return load();
    case "routes":return routeEditor(id);
    case "locations":case "events":return editLore(cmd,id);
    case "remove-routes":case "remove-locations":case "remove-events":return removeLore(cmd.slice(7),id);
    case "tab":
      if(!canLeave())return;
      if(["Users","Map","Activity","Chats","Quests","Model logs","Settings"].includes(id)||location.hash.startsWith("#logs")||location.hash.startsWith("#quests/")||["#users","#map","#activity","#chats","#quests","#settings"].includes(location.hash))
        history.replaceState(null,"",location.pathname+location.search+(id==="Model logs"?"#logs":id==="Quests"?"#quests":id==="Chats"?"#chats":id==="Map"?"#map":id==="Activity"?"#activity":id==="Users"?"#users":id==="Settings"?"#settings":""));
      tab=id;selected="";return load();
    case "close":return modal.close();
    case "create":return popup("New world",nameField(""),"create");
    case "holdings":{
      const fresh=await request(base()+"state");
      const n=fresh.npcs.find(n=>n.id===id);
      if(!n)throw Error("Character unavailable. Refresh the page.");
      data=fresh;
      render();
      return inspectHoldings(n);
    }
    case "appointments":case "memories":case "relationships":return characterDetails(npcById(id),cmd);
    case "npc":return npcEditor(data.npcs.find(n=>n.id===id));
    case "suggestion":{
      const o=npcById(id).item_proposal;
      return popup("Suggested object",nameField(o.name)+field("description","Public description",o.description,"area")+attributes({})+uniquePlace()+button("Reject suggestion","discard",id),"approve-item",id,"Approve type");
    }
    case "discard":{
      await request(base()+"reject-item",{id,proposal_id:npcById(id).item_proposal.id});
      modal.close();return load();
    }
    case "object":{
      const o=data.objects.find(o=>o.id===id)||{};
      return popup(id?"Edit object":"New object",nameField(o.name)+field("description","Description · optional",o.description,"area")+attributes(o)+(id?"":uniquePlace()),"objects",id);
    }
    case "approvePlayer":case "declinePlayer":{
      const action=cmd==="approvePlayer"?"approve":"decline";
      if(action==="decline"&&!confirm("Decline this registration and release the username?"))return;
      await request(base()+"accounts",{action,id});
      await load();return toast(action==="approve"?"Registration approved":"Registration declined");
    }
    case "resetPlayer":{
      const name=passport(id);
      if(!confirm("Replace the password for "+name+" and sign out all their sessions?"))return;
      const result=await request(base()+"accounts",{action:"reset",id});
      popup("One-time password for "+name,`<div class="stack"><p>Share this privately. It expires in 30 minutes and is shown only once.</p>
        <input id="temporaryPassword" readonly aria-label="One-time password" value="${esc(result.temporary_password)}">
        <p>After signing in, the player has 10 minutes to set a new password.</p></div>`);
      const field=$("#temporaryPassword");
      field.select();field.onclick=()=>field.select();
      modal.addEventListener("close",()=>field.remove(),{once:true});
      return;
    }
    case "grant":{
      const person=data.users.find(u=>u.id===id);
      const options=data.objects.filter(o=>o.portable!==false&&!o.unique);
      popup("Give item to "+person.name,`
        <label>Object type<select name="item"><option value="">Create new type</option>
          ${options.map(o=>option(o.id,o.name)).join("")}</select></label>
        <div class="stack" id="new-type">
          ${field("name","Name","","text","required maxlength=100")}
          ${field("description","Description · optional","","area")}
          <small>New types are portable and tradable.</small>
        </div>
        ${field("quantity","Quantity to add",1,"number","required min=1 max=1000000000 step=1")}
        <small>Adds to the existing inventory and records the grant in Activity.</small>
      `,"grant",id,"Give item");
      modal.querySelector("form").dataset.request=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
      modal.querySelector("select").onchange=e=>{
        const hidden=!!e.target.value;
        $("#new-type").hidden=hidden;
        $("#new-type").querySelectorAll("input,textarea").forEach(i=>i.disabled=hidden);
      };
      return;
    }
    case "inventory":{
      const u=data.users.find(u=>u.id===id);
      return popup(u.name+" · Inventory",inventory(u.inventory,u.id),"inventory",id);
    }
    case "start":{
      const free=data.npcs.filter(n=>!n.busy&&n.status!=="draft"&&n.condition?.state!=="sleeping");
      const initial=free.find(n=>free.some(m=>m!==n&&m.location===n.location))?.location||"";
      popup("NPC conversation",`
        ${locationSelect(data.world.locations,initial,data.world.name)}
        <small>Choose at least two available characters here. After creating a session, step through rounds or run automatically.</small>
        <div id="attendees" class="stack"></div>
        ${check("public","Public conversation · read-only for players present here",false)}
        ${field("topic","Conversation topic","","area")}${field("max_rounds","Round limit",10,"number","required min=1 max=1000")}`,"sessions","","Create session");
      const picker=$("dialog [name=location]");
      picker.onchange=()=>{
        const local=data.npcs.filter(n=>n.status!=="draft"&&n.condition?.state!=="sleeping"&&(n.location||"")===picker.value);
        $("#attendees").innerHTML=local.map(n=>`<label class="inline"><input type="checkbox" name="npcs" value="${esc(n.id)}" ${n.busy?"disabled":""}>${esc(n.name)}${n.busy?" · Busy":""}</label>`).join("")||empty("No characters at this location.");
      };
      return picker.onchange();
    }
    case "log":{
      const detail=await request(base()+"logs/"+encodeURIComponent(id));
      return popup("Model exchange",`${modelRoute(detail)}${modelLogTimes(detail)}${modelMetrics(detail.metrics)}<h3>Raw exchange</h3><pre>${esc(JSON.stringify(detail,null,2))}</pre>`);
    }
    case "back":selected="";return load();
    case "session":selected=id;return load();
    case "end":if(!confirm("End this session and release its participants?"))return;
    case "run":case "step":case "pause":case "cancel":
      await request(base()+"sessions/"+encodeURIComponent(id)+"/"+cmd,{});
      return load();
  }
}
async function checkProposal(id){
  const fresh=(await request(base()+"state")).npcs.find(n=>n.id===id);
  if(JSON.stringify(fresh?.proposal)!==JSON.stringify(npcById(id).proposal))throw Error("Proposal changed. Close the editor and refresh.");
}
async function save(form){
  const fd=new FormData(form);
  let body=Object.fromEntries(fd);
  const kind=form.dataset.form;
  if(form.id==="login"){
    await request(prefix+"admin/login",body);
    form.reset();
    return load();
  }
  if(form.dataset.id)body.id=form.dataset.id;
  if(kind==="locations"||kind==="events"||kind==="routes")return applyLore(kind,body);
  if(kind==="create"&&!canLeave())return;
  if(kind==="world"){
    body={...body,...draft,autonomous:fd.has("autonomous"),speed:Number(body.speed),idle_minutes:Number(body.idle_minutes),conversation_limit:Number(body.conversation_limit)};
    const fresh=await request(base()+"state");
    if(Object.keys(body).some(k=>JSON.stringify(fresh.world[k])!==JSON.stringify(data.world[k]))){
      throw Error("The world changed while you were editing. Copy your changes and refresh.");
    }
  }
  if(kind==="workplaces")body=workPayload(body.id);
  if(kind==="rhythm"){
    body.awake_hours=Number(body.awake_hours);
    body.sleep_hours=Number(body.sleep_hours);
  }
  if(kind==="daylight")body.twilight=Number(body.twilight);
  if(kind==="providers")body=routingPayload(fd,data.providers);
  if(kind==="password"&&!canLeave())return;
  if(kind==="propose")return generateHome(body.id,body.parent);
  if(kind==="approve"){
    await checkProposal(form.dataset.id);
    body={id:form.dataset.id,proposal:proposalValue()};
  }
  if(kind==="items"){
    body.owner=form.elements.owner.value;
    body.quantity=Number(body.quantity);
  }
  if(kind==="approve-item")body.proposal_id=npcById(body.id).item_proposal.id;
  if(kind==="objects"||kind==="approve-item"){
    for(const k of Object.keys(flags))body[k]=fd.has(k);
    if(body.unique&&body.initial)body.placement={holder:body.initial};
    delete body.initial;
    body.comfort=Number(body.comfort);
  }
  if(kind==="grant"){
    body.request_id=form.dataset.request;
    body.quantity=Number(body.quantity);
  }
  let url=base()+kind;
  if(kind==="password"){
    if(body.password!==body.confirm)throw Error("Passwords do not match.");
    delete body.confirm;
    url=prefix+"admin/password";
  }
  if(kind==="create")url=prefix+"worlds";
  if(kind==="sessions"){
    body.public=fd.has("public");
    body.npcs=fd.getAll("npcs");
    if(body.npcs.length<2)throw Error("Choose at least two characters.");
    body.max_rounds=Number(body.max_rounds);
  }
  if(kind==="npcs"||kind==="inventory"){
    body.inventory={};
    for(const o of data.objects){
      const qty=Number(body["item-"+o.id]);
      if(qty)body.inventory[o.id]=qty;
      delete body["item-"+o.id];
    }
  }
  if(kind==="npcs"){
    if(!body.id)body.sleepless=fd.has("sleepless");
    body.wakeable=fd.has("wakeable");
    body.permanent=rowsValue($("#permanent"),body).map(m=>m.permanentText).filter(Boolean);
    body.important={};body.note_sources={};
    if($("#important"))for(const {person,note,sourceNote} of rowsValue($("#important"),body)){
      if(note){(body.important[person]??=[]).push(note);(body.note_sources[person]??=[]).push(sourceNote===""?null:Number(sourceNote));}
    }
    body.schedule=rowsValue($("#schedule"),body).map(({appointment,...row})=>({...row,location:appointment}));
    const old=data.npcs.find(n=>n.id===body.id);
    if(old?.revision)body.revision=old.revision;
    body.portrait=$("#preview").getAttribute("src");
    body.private=fd.has("private");
    body.relationships={};
    for(const key of Object.keys(body))if(key.startsWith("rel-")){
      if(body[key].trim())body.relationships[key.slice(4)]=body[key].trim();
      delete body[key];
    }
    body.memories=(old?.memories||[]).map((m,i)=>{
      const text=body["memo-"+i].trim();
      delete body["memo-"+i];
      return {...m,text};
    }).filter(m=>m.text);
  }
  // Don't replace a character's newly acquired memories with an older form.
  if(body.id&&["inventory","npcs","objects"].includes(kind)){
    const collection=kind==="inventory"?"users":kind;
    const record=snapshot=>snapshot[collection].find(r=>r.id===body.id);
    const fresh=await request(base()+"state");
    const fields=kind==="inventory"?["inventory"]:Object.keys(body).filter(k=>k!=="revision");
    if(fields.some(k=>JSON.stringify(record(fresh)?.[k])!==JSON.stringify(record(data)?.[k]))){
      throw Error("This record changed while you were editing. Copy your changes, close the editor and refresh.");
    }
    if(kind==="npcs"&&record(fresh)?.revision)body.revision=record(fresh).revision;
  }
  const result=await request(url,body);
  if(kind==="world")dirty=false;
  if(kind==="create"){wid=result.id||wid;$("#page").replaceChildren()}
  if(kind==="sessions")selected=result.id;
  modal.close();
  if(kind==="password"){
    signedOut();
    return toast("Password updated. Sign in again.");
  }
  await load();
  if(kind==="npcs"&&!body.id&&npcById(result.id)?.status==="draft")return homeEditor(npcById(result.id));
  toast("Saved");
}
document.addEventListener("submit",e=>{
  e.preventDefault();
  guard(()=>save(e.target));
});
document.addEventListener("click",e=>{
  const btn=e.target.closest("[data-cmd]");
  if(btn)guard(()=>command(btn.dataset.cmd,btn.dataset.id));
});
$("#worlds").onchange=e=>guard(async()=>{
  if(!canLeave()){e.target.value=wid;return}
  const previous=wid;
  wid=e.target.value;
  selected="";
  try{await load()}catch(err){wid=previous;e.target.value=previous;throw err}
});
$("#refresh").onclick=()=>guard(()=>canLeave()&&load());
$("#logout").onclick=()=>guard(async()=>{
  if(!canLeave())return;
  await request(prefix+"admin/logout",{});
  signedOut();
});
let polling=false;
setInterval(async()=>{
  if(polling||working||studio.hidden||modal.open||document.hidden)return;
  if(tab!=="Characters"&&tab!=="Users"&&tab!=="Quests"&&tab!=="Map"&&tab!=="Activity"&&tab!=="Chats"&&tab!=="Model logs"&&!(tab==="Sessions"&&selected))return;
  polling=true;
  try{await load(true)}catch(err){toast(err.message,true)}finally{polling=false}
},1800);
load().catch(()=>{});
