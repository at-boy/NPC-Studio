"use strict";
const $=id=>document.getElementById(id);
const paths={
  search:"M10 3a7 7 0 1 1 0 14 7 7 0 1 1 0-14M15 15l6 6",
  gem:"M3 9l5-6h8l5 6-9 12L3 9H21M9 9l3 12 3-12-3-6-3 6",
  book:"M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15",
  menu:"M3 5h18M3 12h18M3 19h18",
  back:"M20 12H4l7-7M4 12l7 7",
  user:"M5 21v-2a7 5 0 0 1 14 0v2M12 3a4 4 0 1 1 0 8 4 4 0 1 1 0-8",
  plus:"M12 4v16M4 12h16",
  gear:"M4 4v16M12 4v16M20 4v16M1 9h6M9 15h6M17 7h6",
  globe:"M12 2a10 10 0 1 0 .1 0M12 2a4 10 0 1 0 .1 0M2 12h20",
  quest:"M5 21V3m0 1c5-4 9 4 15 0v10c-6 4-10-4-15 0",
  pack:"M9 5V2h6v3M5 20V9a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v11H5ZM8 20v-7h8v7M9 9h6",
  trade:"M2 8h19l-5-5M22 16H3l5 5",
  bubble:"M4 4h16v13H9l-5 4Z"
};
function icon(key){
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  const path=document.createElementNS(svg.namespaceURI,"path");
  for(const [k,v] of Object.entries({viewBox:"0 0 24 24",stroke:"currentColor",fill:"none","stroke-width":"1.7","stroke-linejoin":"round","stroke-linecap":"round","aria-hidden":true}))svg.setAttribute(k,v);
  path.setAttribute("d",paths[key]);svg.append(path);return svg;
}
document.querySelectorAll("[data-icon]").forEach(b=>b.prepend(icon(b.dataset.icon)));
function el(tag,text="",cls=""){
  const n=document.createElement(tag);n.textContent=text;n.className=cls;return n;
}
function button(text,fn,cls=""){
  const b=el("button",text,cls);b.type="button";b.onclick=fn;return b;
}
let data={npcs:[],sessions:[],objects:[]},username="",sid="",chosen=new Set(),pending=false,revision=0;
let messageTimer,refreshTimer,painted={};
const world=()=>$("world").value;
const api=()=>"/api/v1/worlds/"+encodeURIComponent(world());
const npc=id=>data.npcs.find(n=>n.id===id);
const players=()=>data.user?data.players||[]:[];
const player=id=>players().find(p=>p.id===id);
const name=id=>id==="narrator"?"World narrator":npc(id)?.name||player(id)?.name||(id===data.user?.id?data.user.name:id);
const active=()=>data.sessions.find(s=>s.id===sid);
function companions(s){
  const ids=s.players||[s.user];
  return ids.map((id,i)=>({id,name:s.player_names?.[i]||player(id)?.name||s.username||"Player"}))
    .filter(p=>p.id&&p.id!==data.user?.id);
}
function displayName(s,id){
  return npc(id)?.name||s.npc_names?.[s.npcs.indexOf(id)]||s.messages.find(m=>m.sender===id)?.name||"Character";
}
const watchOnly=s=>!!s.public&&!s.room;
function names(s){
  if(s.narrator)return "World narrator";
  if(watchOnly(s))return "Public · "+(s.npcs.map(id=>displayName(s,id)).join(", ")||"Watch only");
  if(s.public)return "Public chat";
  return [...companions(s).map(p=>p.name),...s.npcs.map(id=>displayName(s,id))].join(", ")||"Private chat";
}
const title=s=>names(s)+(s.status==="open"?" · Active":"");
function error(err){
  const p=$("alert");($("modal").open?$("modal"):document.body).append(p);
  p.textContent=err.message;p.hidden=false;clearTimeout(messageTimer);
  messageTimer=setTimeout(()=>p.hidden=true,5000);
}
async function request(path,body){
  const response=await fetch(path,body===undefined?{cache:"no-store"}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const payload=await response.json();
  if(username && (response.status===401 || (response.status===403 && payload.detail==="Sign in as this player")))location.reload();
  if(!response.ok)throw Error(typeof payload.detail==="string"?payload.detail:"Check the submitted values.");
  return payload;
}
function changed(key,obj){
  const next=JSON.stringify(obj);if(painted[key]===next)return false;
  painted[key]=next;return true;
}
async function refresh(){
  clearTimeout(refreshTimer);
  const seq=++revision;
  try{
    const next=await request(api()+"/state"+(username?"?username="+encodeURIComponent(username):""));
    if(seq!==revision)return;
    data=next;render();
  }catch(e){if(seq===revision)error(e)}
  finally{if(seq===revision)refreshTimer=setTimeout(refresh,active()?.busy?450:active()?1400:2600)}
}
async function post(path,values={},after=()=>{}){
  if(pending)return;
  pending=true;$("world").disabled=true;revision++;clearTimeout(refreshTimer);
  const title=$("send").textContent;
  if(path.endsWith("/messages")){$("send").textContent="Sending…";$("send").disabled=true}
  try{
    const result=await request(api()+path,{username,...values});
    after(result);
  }catch(e){error(e)}
  finally{
    await refresh();
    pending=false;$("world").disabled=false;
    $("send").textContent=title;$("send").disabled=!!active()?.busy;
  }
}
function drawer(show){$("rail").classList.toggle("open",show);$("shade").hidden=!show}
$("show").onclick=()=>drawer(true);
$("hide").onclick=$("shade").onclick=()=>drawer(false);
function visit(id=""){
  if(pending)return;
  sid=id;chosen.clear();drawer(false);painted={};$("compose").reset();
  render();refresh();
}
$("new").onclick=$("back").onclick=()=>visit();
$("identity").onclick=async()=>{
  if(pending)return;
  try{await request(api()+"/account/logout",{});location.reload()}catch(e){error(e)}
};
let accessMode="login";
function access(mode,message=""){
  accessMode=mode;
  const reset=mode==="reset",login=mode==="login";
  $("gateTitle").textContent=reset?"Set a new password":login?"Welcome back":"Register a player";
  $("credentials").hidden=$("credentials").disabled=false;
  $("pass").value=$("repeat").value="";
  $("pass").autocomplete=login?"current-password":"new-password";
  $("pass").minLength=login?1:10;
  $("passLabel").textContent=login?"Password or one-time password":"New password · 10 characters minimum";
  $("repeatLabel").hidden=login;$("repeat").required=!login;
  $("username").readOnly=reset;$("world").disabled=reset;
  $("toggleRegister").hidden=reset;
  $("toggleRegister").textContent=login?"Register a new player":"Back to sign in";
  $("submitLogin").textContent=reset?"Save password and enter":login?"Sign in":"Request approval";
  $("accessHint").textContent=reset?"Finish within 10 minutes. Your one-time password has been used.":login?
    "Forgot your password? Ask an administrator for a one-time password.":
    "An administrator must approve your registration before you can sign in.";
  $("accountStatus").textContent=message;
  $(reset?"pass":"username").focus();
}
$("world").onchange=()=>{$("username").value="";access("login")};
$("toggleRegister").onclick=()=>access(accessMode==="register"?"login":"register");
$("enter").onsubmit=async e=>{
  e.preventDefault();
  if(pending||!world())return;
  const name=$("username").value.trim(),password=$("pass").value;
  if(accessMode!=="login"&&password!==$("repeat").value){
    $("accountStatus").textContent="The passwords do not match.";return;
  }
  pending=true;$("world").disabled=$("credentials").disabled=true;
  try{
    const result=await request(api()+"/account/"+accessMode,{username:name,password});
    if(result.pending)return access("login","Registration submitted. Wait for administrator approval before signing in.");
    if(result.reset)return access("reset");
    username=result.name;
    $("pass").value=$("repeat").value="";
    $("activeWorld").textContent=$("world").selectedOptions[0].text;
    document.body.classList.remove("locked");
    $("gate").hidden=true;
    await refresh();
  }catch(err){$("accountStatus").textContent=err.message}
  finally{pending=false;$("world").disabled=accessMode==="reset";$("credentials").disabled=false}
};
$("changePassword").onclick=()=>{
  drawer(false);
  const form=el("form","","passwordForm");
  form.innerHTML=`<label>Current password<input type="password" name="current" required autocomplete="current-password" maxlength="256"></label>
    <label>New password · 10 characters minimum<input type="password" name="next" autocomplete="new-password" minlength="10" maxlength="256" required></label>
    <label>Confirm password<input type="password" name="repeat" autocomplete="new-password" required maxlength="256"></label>
    <button class="primary">Save password</button>`;
  form.onsubmit=async e=>{
    e.preventDefault();
    const {current,next,repeat}=form.elements;
    if(next.value!==repeat.value)return error(Error("The passwords do not match."));
    const submit=form.querySelector("button");
    submit.disabled=true;
    try{
      await request(api()+"/account/change",{username,current_password:current.value,password:next.value});
      form.reset();showModal("Password changed",el("p","Other sessions have been signed out."));
    }catch(err){error(err)}finally{submit.disabled=false}
  };
  showModal("Change password",form);
  $("modal").addEventListener("close",()=>form.reset(),{once:true});
};
function begin(mode){
  const party=mode==="public"?{public:true}:mode==="narrator"?{narrator:true}:{
    npcs:[...chosen].filter(npc),players:[...chosen].filter(player)
  };
  post("/sessions",party,s=>{
    sid=s.id;chosen.clear();painted={};$("compose").reset();
  });
}
$("begin").onclick=()=>begin("private");
$("narrate").onclick=()=>begin("narrator");
$("public").onclick=()=>begin("public");
const sessionPath=verb=>"/sessions/"+encodeURIComponent(sid)+"/"+verb;
$("end").onclick=()=>{if(confirm("End this session? Your history will remain available."))post(sessionPath("end"))};
$("stop").onclick=()=>post(sessionPath("cancel"));
$("compose").onsubmit=e=>{
  e.preventDefault();
  const speech=$("speech").value.trim(),action=$("action").value.trim();
  if((speech||action)&&!active()?.busy)post(sessionPath("messages"),{speech,action},()=>{$("compose").reset()});
};
$("speech").onkeydown=e=>{
  if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("compose").requestSubmit()}
};
function cover(n){
  const frame=el("span","","cover");
  if(n.portrait){
    const pic=el("img");pic.alt="";pic.src=n.portrait;frame.append(pic);
    pic.onerror=()=>frame.textContent=n.name.slice(0,1);
  }else frame.textContent=n.name.slice(0,1);
  return frame;
}
function avatar(n){
  const frame=cover(n);frame.className="portrait";return frame;
}
function showModal(heading,...nodes){
  $("heading").textContent=heading;$("content").replaceChildren(...nodes);
  if(!$("modal").open)$("modal").showModal();
}
$("dismiss").onclick=()=>$("modal").close();
function items(stock){
  const list=el("section");
  for(const obj of data.objects){
    if(!stock?.[obj.id])continue;
    const row=el("div","","row"),text=el("div",obj.name);
    if(obj.description)text.append(el("p",obj.description));
    row.append(text,el("strong","×"+stock[obj.id]));list.append(row);
  }
  if(!list.children.length)list.append(el("p","No items yet."));
  return list;
}
const stockOf=p=>p.stock??p.inventory??{};
function sheet(n){
  showModal(n.name,cover(n),el("p",n.description),el("h3","Inventory"),items(stockOf(n)));
}
// The server supplies the exact menu for this person at this location.
// Keep document contents in this panel only, never in the conversation log.
const goods=()=>data.items||[];
const object=id=>goods().find(x=>x.id===id);
const caption=x=>x.title||x.name;
const actions=id=>Object.entries(data.actions||{}).filter(([,body])=>body.id===id);
let panel=null;
function containers(item){
  const chain=[],seen=new Set();
  while(item&&!seen.has(item.id)){
    chain.unshift(item);seen.add(item.id);
    item=item.holder.startsWith("item:")?object(item.holder.slice(5)):null;
  }
  return chain;
}
function carried(item){
  return containers(item)[0].holder==="person:"+data.user.id;
}
function details(x){
  const tags=[x.title&&x.name,x.container&&(x.open?"Open":"Closed"),
    x.unique&&"Unique",x.writable&&"Document",x.consumable&&"Consumable",!x.portable&&"Fixture",
    x.owner&&(x.owner===data.user.id?"Yours":"Owned"),x.visibility!=="visible"&&x.visibility];
  return tags.filter(Boolean).join(" · ");
}
function chooseView(tab,id=""){
  panel={tab,id,context:here()};
  showModal("Objects",el("section","","goods"));
  drawGoods(true);
}
$("nearby").onclick=$("around").onclick=()=>chooseView("place");
$("pack").onclick=$("quick").onclick=()=>{drawer(false);chooseView("bag")};
$("modal").addEventListener("close",()=>{
  panel=null;
  $("content").replaceChildren();
});
function itemButton(x){
  const b=button("",()=>chooseView(carried(x)?"bag":"place",x.id),"object");
  b.prepend(icon(x.writable?"book":x.container?"pack":"gem"));
  const label=el("span");label.append(el("strong",caption(x)));
  const nested=containers(x).slice(0,-1).map(caption);
  label.append(el("small",[...nested,details(x)].filter(Boolean).join(" › ")));
  b.append(label,el("b","›"));return b;
}
function runAction(label,body,text,quantity){
  if(pending)return;
  if(JSON.stringify(data.actions?.[label])!==JSON.stringify(body)){
    error(Error("This action changed. Check the current options."));return;
  }
  const item=object(body.id);
  if(["give","give_stack"].includes(body.op)&&!confirm(label+"? You will transfer ownership."))return;
  if(body.op==="use"&&item?.consumable&&!confirm("Consume "+caption(item)+"?"))return;
  const previous=panel;
  if(panel)panel.result=null;
  const action=quantity===undefined?body:{...body,quantity};
  post("/interact",text===undefined?action:{...action,text},result=>{
    if(panel!==previous)return;
    panel.result=result;panel.editor=null;
    if(["give","give_stack","deposit","withdraw"].includes(body.op))panel.id="";
    if(body.op==="deposit")panel.tab="place";
    if(body.op==="withdraw")panel.tab="bag";
    delete painted.goods;
  });
}
function editDocument(label,body){
  const editor=el("form","","writing"),area=el("textarea");
  area.rows=6;area.maxLength=16000;area.required=true;area.placeholder="Write an entry…";
  area.setAttribute("aria-label","Document entry");
  const save=el("button",body.op==="append"?"Append entry":"Save entry","primary");
  const note=el("small","Your name is recorded. Anyone with access to the document can read the entry.");
  const cancel=button("Cancel",()=>{panel.editor=null;drawGoods(true)});
  editor.append(el("h3",label),area,note,cancel,save);
  editor.onsubmit=e=>{
    e.preventDefault();
    if(area.value.trim())runAction(label,body,area.value);
  };
  panel.editor={node:editor,save,note,label,body};
  panel.result=null;drawGoods(true);area.focus();
}
function placeSupplies(label,body){
  const max=Math.min(1000,stockOf(data.user)[body.id]);
  const form=el("form","","writing"),wrap=el("label","Quantity to place here");
  const amount=el("input");
  amount.type="number";amount.min=1;amount.max=max;amount.value=1;
  amount.required=true;amount.step=1;amount.inputMode="numeric";
  wrap.append(amount);
  form.append(wrap,el("button","Place here","primary"));
  form.onsubmit=e=>{
    e.preventDefault();
    runAction(label,body,undefined,Number(amount.value));
  };
  return form;
}
function actionButton(label,body){
  if(body.op==="deposit")return placeSupplies(label,body);
  const write=["write","append"].includes(body.op);
  return button(label,()=>write?editDocument(label,body):runAction(label,body),"tool");
}
function drawGoods(force=false){
  if(!panel||!$("modal").open)return;
  if(!data.user||panel.context!==here()){
    $("modal").close();return;
  }
  const {id,result,editor}=panel;
  if(editor&&!force){
    const stale=JSON.stringify(data.actions?.[editor.label])!==JSON.stringify(editor.body);
    editor.save.disabled=stale;
    editor.note.textContent=stale?"This document changed or moved. Copy your draft before leaving.":
      "Your name is recorded. Anyone with access to the document can read the entry.";
    return;
  }
  const stock=stockOf(data.user),copies=data.user.stack_ids||{};
  const snapshot=[goods(),data.actions,stock,copies,data.objects];
  if(!force&&!changed("goods",snapshot))return;
  if(force)painted.goods=JSON.stringify(snapshot);
  const root=$("content").querySelector(".goods");
  if(!root)return;
  root.replaceChildren();
  const x=object(id);
  if(x)panel.tab=carried(x)?"bag":"place";
  const bag=panel.tab==="bag";
  $("heading").textContent=bag?"My inventory":"Surroundings";
  if(force||result)$("modal").scrollTop=0;
  if(editor){root.append(editor.node);return}
  const tabs=el("section","","tabs");
  for(const [key,title] of [["place","Around me"],["bag","Inventory"]]){
    const b=button(title,()=>chooseView(key));b.setAttribute("aria-pressed",panel.tab===key);tabs.append(b);
  }
  root.append(tabs);
  if(result){
    const note=el("p",result.message,"receipt");note.setAttribute("role","status");root.append(note);
    if(result.learned?.length){
      const clues=el("section","","pages");
      clues.append(el("h3","Knowledge"));
      for(const f of result.learned)clues.append(el("strong",f.topic),el("p",f.text));
      root.append(clues);
    }
    if(result.offers?.length){
      root.append(el("h3","Quest offers"),...result.offers.map(t=>el("p",t)),
        button("Review in My quests",()=>{panel=null;$("journal").click()}));
    }
    if(result.entries&&x&&actions(x.id).some(([,a])=>a.op==="read")){
      const pages=el("section","","pages");
      for(const row of result.entries){
        pages.append(el("strong",row.name),el("time",new Date(row.time).toLocaleString()),el("p",row.text));
      }
      if(pages.children.length)root.append(pages);
    }
  }
  if(id&&!x){
    root.append(el("p","This item is no longer within reach."));panel.id="";panel.result=null;
  }
  if(x){
    const crumb=containers(x).map(caption).join(" › ");
    root.append(el("h3",crumb),el("small",details(x)));
    if(x.description)root.append(el("p",x.description));
    const tools=el("section","","tools");
    const records=actions(x.id).filter(([,body])=>body.op==="document");
    for(const [label,body] of actions(x.id))if(body.op!=="document")tools.append(actionButton(label,body));
    if(records.length){
      const label=el("label","Record known information"),select=el("select");
      records.forEach(([title],i)=>select.append(new Option(title,String(i))));
      label.append(select);
      const preview=el("p");
      select.onchange=()=>{
        const id=records[select.value][1].target;
        preview.textContent=data.lore?.known.find(f=>f.id===id)?.text||"";
      };
      select.onchange();
      const form=el("div","","writing");
      form.append(label,preview,el("small","Readers can learn this account. Its original sources stay attached."),
        button("Record in document",()=>runAction(...records[select.value])));
      tools.append(form);
    }
    root.append(tools);
    if(x.container&&x.open){
      root.append(el("h3","Inside"));
      const children=goods().filter(y=>y.holder==="item:"+x.id);
      if(!children.length)root.append(el("p","Nothing visible."));
      for(const child of children)root.append(itemButton(child));
    }
    return;
  }
  const grouped=new Set();
  if(!bag){
    root.append(el("h3",placeName(here())));
    for(const [label,body] of actions(""))root.append(actionButton(label,body));
  }else{
    root.append(el("h3","Supplies"));
    const stacks=data.objects.filter(o=>stock[o.id]);
    if(!stacks.length)root.append(el("p","No supplies yet."));
    for(const obj of stacks){
      const row=el("article","","stock");
      row.append(el("strong",obj.name+" × "+stock[obj.id]));
      if(obj.description)row.append(el("small",obj.description));
      for(const [label,body] of actions(obj.id))row.append(actionButton(label,body));
      const ids=copies[obj.id]||[];
      if(ids.length){
        ids.forEach(id=>grouped.add(id));
        const list=el("details");
        list.append(el("summary","Inspect individual copies ("+ids.length+")"));
        list.ontoggle=()=>{
          if(!list.open||list.children.length>1)return;
          const byId=new Map(goods().map(item=>[item.id,item]));
          for(const id of ids){
            const item=byId.get(id);
            if(item)list.append(itemButton(item));
          }
        };
        row.append(list);
      }
      root.append(row);
    }
  }
  const visible=goods().filter(row=>!grouped.has(row.id)&&carried(row)===bag);
  if(bag&&grouped.size&&!visible.length)return;
  root.append(el("h3",bag?"Carried objects":"Visible objects"));
  if(!visible.length)root.append(el("p",bag?"Nothing carried.":"Nothing visible here."));
  for(const row of visible)root.append(itemButton(row));
}
function drawVisit(){
  const guest=data.user?.guest_of,invite=data.user?.invitation,box=$("visit");
  if(!changed("visit",[guest,invite,here(),data.user?.id]))return;
  box.hidden=!invite&&!guest;
  box.replaceChildren();
  if(guest)box.append(el("strong",npc(guest)?"Visiting "+npc(guest).name:"Visiting a private home"),
    el("span","Leaving ends your visit."));
  if(!invite)return;
  const host=npc(invite.host)?.name||"Your host";
  const location=locate(invite.home)?.name||"their home";
  const respond=accept=>post("/visit",{accept},()=>{
    if(accept){sid="";chosen.clear();painted={};$("compose").reset();$("lobby").scrollTop=0}
  });
  box.append(el("strong",host+" invites you to "+location+"."),
    button("Visit together",()=>respond(true),"primary"),button("Decline",()=>respond(false)));
}
function drawSurroundings(){
  drawVisit();
  drawGoods();
  $("nearby").disabled=$("around").hidden=!data.user;
  if(!data.user){$("objects").textContent="";return}
  const visible=goods().filter(x=>!carried(x));
  const names=visible.slice(0,3).map(caption).join(" · ");
  $("objects").textContent=names+(visible.length>3?" +"+(visible.length-3):"")||"Search this place";
}

function ancestry(place){
  const chain=[],seen=new Set();
  while(place&&!seen.has(place.id)){
    chain.unshift(place);seen.add(place.id);
    if(data.world.journeys?.some(j=>j.vehicle===place.id)){
      chain.unshift({name:place.vehicle==="ship"?"At sea":"On the road"});
      break;
    }
    place=data.world.locations.find(p=>p.id===place.parent);
  }
  return chain;
}
function breadcrumb(place){
  return ancestry(place).map(p=>p.name).join(" › ");
}
const here=()=>data.user?.location||"";
const locate=id=>(data.world?.locations||[]).find(p=>p.id===id);
const placeName=id=>id?locate(id)?.name||"Location":data.world?.name;
const minutes=hours=>Math.round(hours*60);
function duration(hours){
  const m=minutes(hours);
  if(!m)return "under a minute";
  return [m>=60?Math.floor(m/60)+"h":"",m%60?m%60+"m":""].filter(Boolean).join(" ");
}
function localTime(stamp){
  if(!stamp)return "";
  if(!/(?:Z|[+-]\d\d:\d\d)$/.test(stamp))return stamp.replace("T"," ");
  try{return new Date(stamp).toLocaleString(undefined,{timeZone:data.world.timezone,dateStyle:"medium",timeStyle:"short"})}
  catch{return stamp}
}
function scene(s){
  const w=data.world||{},places=w.locations||[];
  const place=s?places.find(p=>s.location?p.id===s.location:p.name===s.location_name):locate(here());
  const title=place?.name||s?.location_name||w.name;
  const chain=ancestry(place);
  const events=(w.events||[]).filter(e=>!e.location||chain.some(p=>p.id===e.location)||s?.narrator||!data.user);
  return {w,places,place,title,events,chain};
}
function sceneDetails(){
  const {w,places,title,events,chain}=scene(active());
  const info=el("section");info.id="sceneDetails";
  for(const entry of [...chain.reverse(),w]){
    if(entry.name!==title)info.append(el("h3",entry.name));
    if(entry.description)info.append(el("p",entry.description));
    if(entry.environment)info.append(el("p",entry.environment));
    if(entry.size)info.append(el("p","Size · "+entry.size));
    if(entry.distance)info.append(el("p","Distance to "+placeName(entry.parent)+" · "+entry.distance));
  }
  if(w.speed&&w.speed!==1)info.append(el("p","World clock · "+w.speed+"× real time"));
  if(w.timezone)info.append(el("small",[localTime(w.local_time),w.timezone].filter(Boolean).join(" · ")));
  if(w.sky)info.append(el("p",skyLabel(w.sky)+" · Sunrise "+w.sky.sunrise+" · Sunset "+w.sky.sunset));
  if(data.opening_hours?.length){
    info.append(el("h3","Posted hours here"));
    for(const hours of data.opening_hours){
      const schedule=hours.days.join(", ")+" · "+hours.start+"–"+hours.end;
      const pause=hours.break_start?"Break "+hours.break_start+"–"+hours.break_end:"";
      info.append(el("p",[hours.open?"Open":"Closed",schedule,pause,hours.facilities].filter(Boolean).join(" · ")));
    }
  }
  info.append(el("h3","Happening now"));
  if(!events.length)info.append(el("p","No events are underway."));
  for(const event of events){
    const location=places.find(p=>p.id===event.location);
    info.append(el("strong",event.name+(location?" · "+breadcrumb(location):"")));
    if(event.description)info.append(el("p",event.description));
  }
  showModal(title,info);
}
function options(picker,rows){
  const previous=picker.value;
  picker.replaceChildren(...rows.map(([id,label])=>new Option(label,id)));
  if(rows.some(([id])=>id===previous))picker.value=previous;
}
function routeDetail(){
  const r=data.world.routes?.find(t=>t.id===$("route").value);
  $("routeDetails").replaceChildren();
  if(!r)return;
  $("routeDetails").append(el("p",[
    placeName(r.vehicle),placeName(r.origin)+" → "+placeName(r.destination),
    duration(r.hours),r.departure?"Scheduled "+localTime(r.departure):"Departs on request"
  ].join(" · ")));
}
$("route").onchange=routeDetail;
$("move").onclick=()=>{
  const location=$("location").value;
  const open=data.sessions.some(t=>!t.public&&!t.narrator&&t.status==="open");
  if(open&&!confirm("Move to "+placeName(location)+"? This ends your private chats here."))return;
  post("/move",{location},()=>{chosen.clear();$("lobby").scrollTop=0});
};
$("depart").onclick=()=>{
  const route=$("route").value;
  if(confirm("Depart with everyone aboard? "+$("routeDetails").textContent))post("/depart",{route});
};
function drawTravel(){
  const w=data.world||{},herePlace=locate(here());
  $("travel").hidden=!data.user;
  if(!data.user){$("journeys").replaceChildren();$("routeDetails").replaceChildren();$("route").replaceChildren();$("location").replaceChildren()}
  $("public").disabled=$("narrate").disabled=!data.user;
  $("trail").textContent=data.user?(herePlace?[w.name,...ancestry(herePlace).slice(0,-1).map(p=>p.name)].join(" › "):"World overview"):"New conversation";
  $("placeName").textContent=data.user?herePlace?.name||w.name:"Choose your company";
  $("intro").textContent=data.user?(herePlace?.description||herePlace?.environment||w.description||""):
    "Enter a username to explore the world and meet people nearby.";
  $("intro").hidden=!$("intro").textContent;
  if(!data.user)return;
  if(!changed("travel",[w.locations,w.exits,w.routes,w.journeys,here(),w.timezone]))return;
  const exits=w.exits||[],routes=w.routes||[];
  $("exits").hidden=!exits.length;
  $("routes").hidden=!routes.length;
  options($("location"),exits.map(id=>{
    const loc=locate(id),out=herePlace?.parent===id;
    const prefix=out?"Exit to ":loc?.vehicle?"Board ":"Enter ";
    const distance=out?herePlace.distance:loc?.distance;
    return [id,prefix+placeName(id)+(distance?" · "+distance:"")];
  }));
  options($("route"),routes.map(r=>[r.id,r.name+" · "+duration(r.hours)]));
  routeDetail();
  $("journeys").replaceChildren();
  for(const j of w.journeys||[]){
    const aboard=ancestry(herePlace).some(p=>p.id===j.vehicle);
    if(!aboard&&![j.origin,j.destination].includes(here()))continue;
    const line=el("p");
    line.append(el("strong",placeName(j.vehicle)+(aboard?" · Aboard":" · In transit")),el("br"),
      placeName(j.origin)+" → "+placeName(j.destination),
      el("br"),"Departed "+localTime(j.start)+" · Arrives "+localTime(j.end));
    $("journeys").append(line);
  }
}
function skyLabel(sky){
  return {dawn:"Dawn",day:"Day",dusk:"Dusk",night:"Night"}[sky?.phase]||"";
}
function drawScene(s){
  const w=data.world||{};
  $("scene").hidden=!w.name;
  if(!s)drawTravel();
  const {title,place,events}=scene(s);
  const detail=place?.environment||w.environment;
  const localEvent=events.find(e=>!e.location||e.location===place?.id);
  const line=[skyLabel(w.sky),w.sky?.local||w.local_time?.slice(11,16),s?breadcrumb(place)||title:title,localEvent?.name||detail].filter(Boolean).join(" · ");
  const label=events.length?events.length+(events.length===1?" event":" events")+" ↗":"Scene details ↗";
  const preview=s?$("currentScene"):$("preview");
  if(changed(preview.id,[line,label])){
    preview.replaceChildren(el("span",line),el("b",label));
    preview.onclick=sceneDetails;
  }
}
function toggle(id){
  if(chosen.has(id))chosen.delete(id);else chosen.add(id);
  drawRoster();
}
function drawPlayers(){
  const local=players();
  const ongoing=data.sessions.filter(s=>s.status==="open"&&(!s.public||watchOnly(s)));
  $("ongoing").hidden=!ongoing.length;
  if(changed("ongoing",ongoing.map(s=>[s.id,names(s),s.messages.length]))){
    $("ongoing").replaceChildren(el("span","Open chats","label"));
    for(const s of ongoing){
      const label=names(s)+(s.messages.length?" · "+s.messages.length:"");
      $("ongoing").append(button(label,()=>visit(s.id)));
    }
  }
  $("players").hidden=!local.length;
  if(changed("players",[local,[...chosen]])){
    $("players").replaceChildren(el("span","Players here","label"));
    for(const p of local){
      const b=button(p.name+(chosen.has(p.id)?" ✓":""),()=>toggle(p.id));
      b.prepend(icon("user"));b.setAttribute("aria-pressed",chosen.has(p.id));
      $("players").append(b);
    }
  }
}
function drawRoster(){
  const container=$("roster");
  for(const id of chosen)if(!player(id)&&(!npc(id)||npc(id).busy||npc(id).sleeping))chosen.delete(id);
  drawPlayers();
  $("privateTitle").textContent=data.user?"Private chat":"Characters";
  $("privateHint").hidden=!data.user;
  if(changed("roster",[data.npcs,players().length,!!data.user])){
    container.replaceChildren();
    for(const n of data.npcs){
      const card=el("article","","card"),select=button("",()=>toggle(n.id),"select");
      select.disabled=n.busy||!!n.sleeping;
      select.append(cover(n),el("strong",n.name),el("p",n.description),el("span","","check"));
      const bottom=el("div");
      const status=n.sleeping?"Sleeping":n.resting?"Resting":n.busy?"Busy":"Available";
      bottom.append(el("span",status,n.sleeping?"asleep":n.busy?"busy":"free"));
      if(n.can_wake&&data.user)bottom.append(button("Ask to wake",()=>post("/wake",{id:n.id})));
      bottom.append(button("Character sheet ↗",()=>sheet(n)));
      card.append(select,bottom);container.append(card);
    }
    if(!data.npcs.length&&!players().length)container.append(el("p","Nobody here yet."));
  }
  data.npcs.forEach((n,i)=>{
    const card=container.children[i],selected=chosen.has(n.id);
    card.classList.toggle("chosen",selected);card.querySelector(".check").textContent=selected?"✓":"";
    card.firstChild.setAttribute("aria-pressed",selected);
  });
  $("launch").hidden=!data.user||(!data.npcs.length&&!players().length);
  $("count").textContent=chosen.size+" selected";
  $("begin").disabled=!chosen.size||!data.user;
}
function render(){
  drawQuestNotice();
  $("journal").disabled=!data.user;
  $("journal").replaceChildren(icon("quest"),"My quests"+(data.user?" · "+(data.quests||[]).filter(q=>["active","offered"].includes(q.status)||q.payout?.state==="reserved").length:""));
  const s=active();
  drawSurroundings();
  drawScene(s);
  $("lobby").hidden=!!s;$("thread").hidden=!s;
  $("enter").hidden=!!data.user;
  $("pack").disabled=$("quick").disabled=!data.user;
  $("identity").replaceChildren(icon("user"),document.createTextNode(data.user?data.user.name+" · Sign out":"Choose username"));
  const history=$("history");
  const sessions=[...data.sessions].sort((a,b)=>b.updated.localeCompare(a.updated));
  if(changed("side",[username,sid,sessions.map(t=>[t.id,title(t),t.updated])])){
    history.replaceChildren();
    for(const t of sessions){
      const link=button("",()=>visit(t.id),sid===t.id?"current":"");
      const text=el("span",names(t));text.append(el("small",(!t.public&&!t.narrator?"Private · ":"")+(t.status==="open"?"Active · ":"")+(t.location_name?t.location_name+" · ":"")+new Date(t.updated).toLocaleDateString()));
      link.append(!t.public&&t.npcs.length===1&&npc(t.npcs[0])?avatar(npc(t.npcs[0])):icon(t.narrator?"book":"bubble"),text);history.append(link);
    }
    if(!sessions.length)history.append(el("p",username?"No conversations yet.":"Enter your username to see past conversations."));
  }
  if(!s){drawRoster();return}
  if(changed("party",[s.id,s.active,s.departures,s.status,s.npcs,s.players,names(s),data.npcs.map(n=>n.id)])){
    const party=$("party");party.replaceChildren();
    if(s.narrator){const h=el("h2",names(s));h.prepend(icon("book"));party.append(h)}
    if(s.public){const h=el("h2","Public chat");h.prepend(icon("bubble"));party.append(h)}
    for(const p of companions(s)){
      const tag=el("span",p.name,"participant");tag.prepend(icon("user"));party.append(tag);
    }
    for(const id of s.npcs){
      if(s.public&&(!npc(id)||s.status!=="open"))continue;
      const left=s.room?Object.hasOwn(s.departures||{},id):!s.active.includes(id);
      const person=button(displayName(s,id)+(s.status==="open"&&left?" · Left":""),()=>sheet(npc(id)));
      if(npc(id))person.prepend(avatar(npc(id)));else person.disabled=true;
      party.append(person);
    }
  }
  const ended=s.status!=="open";
  $("compose").hidden=ended||watchOnly(s);
  $("end").hidden=ended||!!s.public;
  $("audience").hidden=!!s.narrator;
  $("audience").replaceChildren(el("b",s.public?"Public":"Private"),document.createTextNode(
    watchOnly(s)?" · Watch only. Use public chat to speak here.":s.public?" · Shared with those present here.":" · Visible to participants and admins."));
  $("action").hidden=!!s.narrator;
  $("trade").hidden=!!s.narrator||!!s.public||!!companions(s).length||!s.active.length;
  $("speech").placeholder=s.narrator?"Ask about this world…":"Speak to the room…";
  $("trade").disabled=$("send").disabled=s.busy;
  $("stop").hidden=!s.busy||!!s.public;
  $("state").textContent=s.error|| (ended?"Session ended":s.busy?(s.narrator?"The narrator is writing…":"Waiting for replies…"):"");
  if(!changed("log",[s.id,s.messages,s.offers,s.partial,s.status,s.busy]))return;
  const log=$("log"),scroll=log.scrollHeight-log.scrollTop-log.clientHeight<80||log.dataset.id!==sid;
  log.dataset.id=sid;log.replaceChildren();
  if(!s.messages.length)log.append(el("p",ended||watchOnly(s)?"No messages witnessed yet.":s.narrator?"Ask about the setting, local events or what you can see around you.":"The room is quiet. Start with a greeting or an action."));
  for(const m of s.messages){
    const entry=el("article","",m.sender===data.user.id?"mine":"");
    const header=el("header",m.name);
    if(npc(m.sender))header.prepend(avatar(npc(m.sender)));
    header.append(el("time",new Date(m.time).toLocaleString()));
    const lines=el("div");
    if(m.action)lines.append(el("em",m.action));
    if(m.speech)lines.append(document.createTextNode(m.speech));
    entry.append(header,lines);log.append(entry);
  }
  for(const [id,speech] of Object.entries(s.partial||{})){
    const entry=el("article");entry.append(el("header",(id==="narrator"?name(id):displayName(s,id))+" · Speaking…"),el("div",speech));log.append(entry);
  }
  for(const offer of s.offers||[])log.append(offerPanel(offer,s));
  if(scroll)log.scrollTop=log.scrollHeight;
}

function requestId(){
  return Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
}
function transact(operation,values,request_id){
  post(sessionPath("trade"),{operation,request_id,...values},()=>$("modal").close());
}
function describe(stock){
  return data.objects.filter(o=>stock[o.id]).map(o=>stock[o.id]+" × "+o.name).join(", ")||"nothing";
}
function offerPanel(o,s){
  const panel=el("article"),body=el("div");
  panel.append(el("header",name(o.sender)+" → "+name(o.target)+" · "+o.status));
  body.append(el("p","Offered · "+describe(o.give)),el("p","Requested · "+describe(o.want)));
  if(o.target===data.user.id&&o.status==="pending"&&!s.busy&&s.status==="open"){
    for(const op of ["accept","reject"]){
      const key=requestId();
      body.append(button(op==="accept"?"Accept":"Reject",()=>transact(op,{offer_id:o.id},key),op==="accept"?"primary":""));
    }
    body.append(button("Counter",()=>trade(o)));
  }
  panel.append(body);return panel;
}
function trade(previous){
  const target=el("select"),label=el("label","Trade with");
  for(const id of active().active)target.add(new Option(name(id),id));
  if(previous){target.value=previous.sender;target.disabled=true}
  label.append(target);
  const fields=el("div");
  function rebuild(){
    const key=requestId(),receiver=npc(target.value);
    if(!receiver)return;
    fields.replaceChildren();
    function quantities(title,inventory,initial){
      fields.append(el("h3",title));
      const values=[];
      for(const obj of data.objects){
        const count=inventory[obj.id]||0;
        if(!count||obj.tradeable===false||obj.unique)continue;
        const row=el("label","","row"),input=el("input");
        Object.assign(input,{type:"number",min:"0",max:String(count),step:"1",value:String(Math.min(initial?.[obj.id]||0,count))});
        row.append(el("span",obj.name+" ("+count+" available)"),input);fields.append(row);
        values.push([obj.id,input]);
      }
      if(!values.length)fields.append(el("p","No items available."));
      return ()=>Object.fromEntries(values.filter(([,input])=>input.valueAsNumber>0).map(([id,input])=>[id,input.valueAsNumber]));
    }
    const give=quantities("You give",stockOf(data.user),previous?.want);
    const want=quantities("You request",stockOf(receiver),previous?.give);
    const submit=button(previous?"Send counteroffer":"Send offer",()=>{
      for(const input of fields.querySelectorAll("input"))if(!input.reportValidity())return;
      const terms={target:receiver.id,give:give(),want:want()};
      if(!Object.keys(terms.give).length&&!Object.keys(terms.want).length)return error(Error("Choose at least one item."));
      if(previous)terms.offer_id=previous.id;
      transact(previous?"counter":"offer",terms,key);
    },"primary");
    fields.append(el("p","For a gift, request nothing in return. No items move until the offer is accepted."),submit);
  }
  target.onchange=rebuild;rebuild();
  showModal(previous?"Counteroffer":"Trade or give",label,fields);
}
$("trade").onclick=()=>trade();
async function init(){
  try{
    const worlds=await request("/api/v1/worlds");
    for(const w of worlds)$("world").add(new Option(w.name,w.id));
    $("world").value="";
  }catch(e){error(e);setTimeout(init,4000)}
}
init();

$("journal").onclick=()=>{
  drawer(false);
  const close=()=>$("modal").close();
  const offer=button("+ Offer quest",()=>showModal("Offer quest",
    QuestBook.editor(data.quest_options,false,b=>post("/quests",b,close))));
  const knowledge=button("My knowledge",()=>{
    const lore=data.lore;
    const list=el("div","","questbook");
    list.append(button("Back to my quests",()=>$("journal").click()));
    if(lore.choices.length){
      const select=el("select"),label=el("label","Choose an action");
      lore.choices.forEach((c,i)=>select.append(new Option(c.label,String(i))));
      label.append(select);
      list.append(label,button("Perform action",()=>post("/lore",{session:lore.session,target:lore.choices[select.value].target},close)));
    }
    list.append(el("small","Open a private chat with one character to ask or share information."));
    if(!lore.known.length)list.append(el("p","No information recorded yet."));
    for(const fact of lore.known){
      const card=el("article","","card");
      card.append(el("h3",fact.topic),el("p",fact.text),el("small",fact.stance+" · Sources "+fact.origins));
      if(fact.conflicts?.length)card.append(el("p","Conflicting reports · "+fact.conflicts.join(", "),"quest-warning"));
      list.append(card);
    }
    showModal("My knowledge",list);
  });
  showModal("My quests",offer,...(data.lore?[knowledge]:[]),
    QuestBook.journal(data,(id,action,body={})=>post("/quests/"+id+"/"+action,body,close)));
};

function incomingQuests(snapshot){
  return snapshot.user?(snapshot.quests||[]).filter(q=>q.assignee===snapshot.user.id&&q.status==="offered").reverse():[];
}
function drawQuestNotice(){
  const box=$("questNotice");
  if(!box)return;
  const offers=incomingQuests(data);
  if(!changed("questNotice",offers))return;
  box.hidden=!offers.length;
  box.replaceChildren();
  if(!offers.length)return;
  const first=offers[0];
  const issuer=first.issuer==="admin"?"Administrator":first.names?.[first.issuer]||"Another character";
  const label=offers.length>1?offers.length+" quest offers":first.issuer==="discovery"?"Discovered quest":"Quest offer from "+issuer;
  const copy=el("div");
  copy.append(el("strong",label),el("span",first.title));
  box.append(copy,button("Review",()=>{
    if(!data.user)return;
    const current=incomingQuests(data);
    if(!current.length)return;
    showModal("Quest offers",QuestBook.journal({...data,quests:current.reverse()},
      (id,action)=>post("/quests/"+id+"/"+action,{},()=>$("modal").close())));
  },"primary"));
}
