"use strict";
const $=q=>document.querySelector(q);
const studio=$("#studio"), page=$("#page"), modal=$("#modal"), alertBox=$("#alert");
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const when=t=>t?new Date(t).toLocaleString():"";
const prefix="/api/v1/";
let data, worlds, wid="default", tab="Characters", timer, serial=0, selected="", working=false;
const base=()=>prefix+"worlds/"+encodeURIComponent(wid)+"/admin/";
const icons={
 Characters:"M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21a8 7 0 0 1 16 0",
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
  tab="Characters";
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
  const list=poll?worlds:await request(prefix+"worlds");
  if(mark!==serial)return;
  if(!list.some(w=>w.id===wid))wid=list[0].id;
  const snapshot=await request(base()+"state");
  if(mark!==serial)return;
  worlds=list;
  data=snapshot;
  if(poll){
    if(tab==="Sessions"&&selected&&!modal.open)showSession();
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
  return !dirty||confirm("Discard the unsaved world changes?");
}
window.addEventListener("beforeunload",e=>{
  if(dirty){e.preventDefault();e.returnValue=true}
});
function locationSelect(locations,value="",fallback="No specific location"){
  return `<label>Location<select name="location">${option("",fallback,value)}${locations.map(l=>option(l.id,l.name,value)).join("")}</select></label>`;
}
function worldEditor(body,w){
  draft={locations:[...(w.locations||[])],events:[...(w.events||[])]};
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
      <div class="row"><h2>Locations</h2>${button("+ Add location","locations")}</div>
      <div id="locations" class="stack"></div>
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
  for(const kind of ["locations","events"]){
    $("#"+kind).innerHTML=draft[kind].map(r=>{
      const place=r.location?draft.locations.find(l=>l.id===r.location)?.name:"Everywhere";
      const schedule=kind==="events"?
        `<small>${esc(place)} · ${esc(r.date||"Daily")} · ${esc(r.time)} · ${esc(r.minutes)} min</small>`:"";
      return `<article class="row lore"><div><h3>${esc(r.name)}</h3>${schedule}
        <p class="hint">${esc(r.description)}</p>${kind==="locations"?`<small>${esc(r.environment)}</small>`:""}</div>
        <div class="inline">${button("Edit",kind,r.id)}${button("Remove","remove-"+kind,r.id,"danger")}</div></article>`;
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
      field("environment","Environment",r.environment,"area")),
    kind,id,"Apply to draft");
}
function removeLore(kind,id){
  if(kind==="locations"&&draft.events.some(e=>e.location===id)){
    throw Error("Move or remove events at this location first.");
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
function render(){
  const titles={
    Characters:button("+ New character","npc","","primary"),
    Sessions:button("+ NPC conversation","start","","primary"),
    Objects:button("+ New object","object","","primary"),
    World:button("+ New world","create","","primary")
  };
  page.innerHTML=`<div class="head"><h1>${esc(tab)}</h1>${titles[tab]||""}</div><div id="body" class="stack"></div>`;
  const body=$("#body");
  if(tab==="Characters"){
    body.innerHTML=`<div class="cards">${data.npcs.map(n=>`<article class="card stack">
      <div class="row"><img alt="" src="${esc(n.portrait||"/static/portraits/1.svg")}"><span class="tag ${n.busy?"busy":""}">${n.busy?"Busy":"Available"}</span></div>
      <div><h2>${esc(n.name)}</h2><p class="hint">${esc(n.description)}</p></div>
      <small>${n.memories.length} memories · ${Object.keys(n.relationships).length} relationships</small>
      ${button("Edit character","npc",n.id)}</article>`).join("")||empty("Create a character to begin your world.")}</div>`;
  }else if(tab==="Sessions"){
    if(selected)return showSession();
    body.innerHTML=field("filter","Find by participant or location","","search");
    body.insertAdjacentHTML("beforeend",data.sessions.slice().sort((a,b)=>b.updated.localeCompare(a.updated)).map(s=>`<article class="card row">
      <div><h3>${esc(sessionName(s))}</h3><small>${esc(when(s.updated))} · Round ${s.round} · ${esc(s.status)}</small></div>
      ${button("View session","session",s.id)}</article>`).join("")||empty("Sessions and transcripts will appear here."));
    $('[name=filter]').oninput=e=>body.querySelectorAll("article").forEach(a=>a.hidden=!a.textContent.toLowerCase().includes(e.target.value.toLowerCase()));
  }else if(tab==="Users"||tab==="Objects"){
    const users=tab==="Users";
    body.innerHTML=(users?data.users:data.objects).map(o=>`<article class="card row">
      <div><h3>${esc(o.name)}</h3><small>${esc(users?quantities(o.inventory):o.description)}</small></div>
      ${button(users?"Edit inventory":"Edit object",users?"inventory":"object",o.id)}</article>`).join("")||empty(users?"Users appear after entering chat.":"Create an object before assigning it to an inventory.");
  }else if(tab==="World"){
    worldEditor(body,data.world);
  }else if(tab==="Model logs"){
    body.innerHTML=data.logs.slice().sort((a,b)=>b.time.localeCompare(a.time)).map(l=>`<div class="card row"><div><strong>${esc(passport(l.npc))}</strong> · ${esc(when(l.time))}<br><small>${esc(l.id)}</small></div>${button("Inspect","log",l.id)}</div>`).join("")||empty("Model calls will appear here.");
  }else{
    const p=data.providers;
    body.innerHTML=`<div class="grid"><form class="card stack" data-form="providers"><h2>Model defaults</h2>
      ${provider(p.provider)}${field("llama_model","llama.cpp model",p.llama_model)}${field("ollama_model","Ollama model",p.ollama_model)}${submit("Save models")}</form>
      <form method="post" class="card stack" data-form="password"><h2>Change password</h2>
      ${field("password","New administrator password","","password","required autocomplete=new-password")}${field("confirm","Repeat new password","","password","required autocomplete=new-password")}${submit("Change password")}</form></div>`;
  }
}
function sessionName(s){return [s.username,s.narrator?"Narrator":"",...s.npcs.map(passport),s.location_name].filter(Boolean).join(" · ")}
function showSession(){
  const s=data.sessions.find(o=>o.id===selected);
  if(!s){selected="";return render()}
  const controls=[button("← All sessions","back")];
  if(s.status==="open"){
    if(!s.username&&!s.narrator){
      if(s.running)controls.push(button("Pause","pause",s.id));
      else if(!s.busy)controls.push(button("Step","step",s.id),button("Run","run",s.id,"primary"));
    }
    if(s.busy)controls.push(button("Cancel turn","cancel",s.id));
    controls.push(button("End session","end",s.id,"danger"));
  }
  const lines=s.messages.map(m=>`<article class="card"><strong>${esc(m.name)}</strong> · <small>${esc(when(m.time))}</small><p><em>${esc(m.action)}</em></p><p>${esc(m.speech)}</p></article>`);
  for(const [id,text] of Object.entries(s.partial||{}))lines.push(empty(passport(id)+" · Draft · "+text));
  $("#body").innerHTML=`<div class="inline">${controls.join("")}</div><h2>${esc(sessionName(s))}</h2>
    <p>${s.running?"Running":s.busy?"Thinking…":esc(s.status)} · Round ${s.round}${s.username||s.narrator?"":" / "+s.max_rounds}${s.narrator?" · Narrated scene":" · Present NPCs · "+esc(s.active.map(passport).join(", ")||"None")}</p>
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
function inventory(inv={}){
  return data.objects.map(o=>field("item-"+o.id,esc(o.name),inv[o.id]||0,"number","min=0 step=1 required")).join("")||empty("Define object types in Objects to add items.");
}
function npcEditor(n={}){
  const people=[...data.npcs.filter(p=>p.id!==n.id),...data.users];
  const relations=people.map(o=>field("rel-"+o.id,esc(o.name)+(data.users.includes(o)?" · User":" · NPC"),n.relationships?.[o.id])).join("");
  const memories=(n.memories||[]).map((m,i)=>`<div>${field("memo-"+i,esc(when(m.time))+" · "+esc(m.participants.map(passport).join(", ")),m.text,"area")}<small>Session ${esc(m.session)}</small></div>`).join("");
  popup(n.id?"Edit character":"New character",`
    ${nameField(n.name)}
    ${field("description","Public description",n.description,"area")}
    <label>Portrait<select id="portrait">
      ${n.portrait?option(n.portrait,"Keep current portrait",n.portrait):""}
      ${[1,2,3].map(i=>option("/static/portraits/"+i+".svg","Portrait "+i)).join("")}
    </select></label>
    <div class="inline card"><img id="preview" alt="Portrait preview" src="${esc(n.portrait||"/static/portraits/1.svg")}">
      <label>Or upload a portrait<input type="file" id="file" accept="image/jpeg,image/png,image/webp"></label></div>
    ${field("personality","Personality",n.personality,"area")}
    ${field("backstory","Backstory",n.backstory,"area")}
    ${field("goals","Goals",n.goals,"area")}
    ${field("knowledge","Knowledge",n.knowledge,"area")}
    ${field("rules","Character rules",n.rules,"area")}
    <label class="inline"><input name="private" type="checkbox" ${n.private?"checked":""}>Restrict memory recall to the same participants</label>
    ${field("foundational","Foundational memories",n.foundational,"area")}
    ${details("Acquired memories · "+(n.memories?.length||0),memories?`<small>Clear the text to remove a memory when saving.</small>${memories}`:empty("No acquired memories yet."))}
    ${details("Relationships",relations||empty("Add another character or user to create relationships."))}
    ${details("Inventory",inventory(n.inventory))}
    ${details("Model override",provider(n.provider,true)+field("model","Model name · leave blank for default",n.model))}
  `,"npcs",n.id,"Save character");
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
  switch(cmd){
    case "locations":case "events":return editLore(cmd,id);
    case "remove-locations":case "remove-events":return removeLore(cmd.slice(7),id);
    case "tab":if(!canLeave())return;tab=id;selected="";return load();
    case "close":return modal.close();
    case "create":return popup("New world",nameField(""),"create");
    case "npc":return npcEditor(data.npcs.find(n=>n.id===id));
    case "object":{
      const o=data.objects.find(o=>o.id===id)||{};
      return popup(id?"Edit object":"New object",nameField(o.name)+field("description","Description · optional",o.description,"area"),"objects",id);
    }
    case "inventory":{
      const u=data.users.find(u=>u.id===id);
      return popup(u.name+" · Inventory",inventory(u.inventory),"inventory",id);
    }
    case "start":return popup("NPC conversation",`
      <small>Select at least two available characters. Start paused, then step through individual rounds or run automatically.</small>
      ${data.npcs.map(n=>`<label class="inline"><input type="checkbox" name="npcs" value="${esc(n.id)}" ${n.busy?"disabled":""}>${esc(n.name)}${n.busy?" · Busy":""}</label>`).join("")}
      ${locationSelect(data.world.locations||[])}
      ${field("topic","Conversation topic","","area")}${field("max_rounds","Round limit",10,"number","required min=1")}`,"sessions","","Create session");
    case "log":{
      const detail=await request(base()+"logs/"+encodeURIComponent(id));
      return popup("Model exchange",`<pre>${esc(JSON.stringify(detail,null,2))}</pre>`);
    }
    case "back":selected="";return load();
    case "session":selected=id;return load();
    case "end":if(!confirm("End this session and release its participants?"))return;
    case "run":case "step":case "pause":case "cancel":
      await request(base()+"sessions/"+encodeURIComponent(id)+"/"+cmd,{});
      return load();
  }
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
  if(kind==="locations"||kind==="events")return applyLore(kind,body);
  if(kind==="create"&&!canLeave())return;
  if(kind==="world"){
    body={...body,...draft};
    const fresh=await request(base()+"state");
    if(Object.keys(body).some(k=>JSON.stringify(fresh.world[k])!==JSON.stringify(data.world[k]))){
      throw Error("The world changed while you were editing. Copy your changes and refresh.");
    }
  }
  let url=base()+kind;
  if(kind==="password"){
    if(body.password!==body.confirm)throw Error("Passwords do not match.");
    delete body.confirm;
    url=prefix+"admin/password";
  }
  if(kind==="create")url=prefix+"worlds";
  if(kind==="sessions"){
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
  if(body.id){
    const collection=kind==="inventory"?"users":kind;
    const record=snapshot=>snapshot[collection].find(r=>r.id===body.id);
    const fresh=await request(base()+"state");
    if(JSON.stringify(record(fresh))!==JSON.stringify(record(data))){
      throw Error("This record changed while you were editing. Copy your changes, close the editor and refresh.");
    }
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
setInterval(()=>{
  if(!working&&!studio.hidden&&!modal.open&&tab==="Sessions"&&selected&&!document.hidden)
    load(true).catch(err=>toast(err.message,true));
},1800);
load().catch(()=>{});
