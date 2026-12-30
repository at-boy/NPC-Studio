"use strict";
const $=id=>document.getElementById(id);
const chosen=new Set();
let data,previous,limit=60;
const node=(tag,value)=>{
  const element=document.createElement(tag);
  if(value!=null)element.textContent=value;
  return element;
};
const day=iso=>iso.slice(0,10);
const stamp=iso=>iso.slice(11,16);
const shortDate=iso=>new Date(day(iso)+"T12:00:00Z").toLocaleDateString("en-GB",{timeZone:"UTC",day:"numeric",month:"short"});
const placeName=id=>data.places.find(p=>p.id===id)?.name||(id?"Elsewhere":"Town Square");
function options(id,label,entries){
  const select=$(id),before=select.value;
  const list=[new Option(label,""),...entries.map(([key,name])=>new Option(name,":"+key))];
  if(JSON.stringify([...select.options].map(o=>[o.value,o.text]))===JSON.stringify(list.map(o=>[o.value,o.text])))return;
  select.replaceChildren(...list);
  if(list.some(o=>o.value===before))select.value=before;
}
function filter(){
  if(!data)return;
  for(const button of $("roster").children)button.setAttribute("aria-pressed",chosen.has(button.dataset.id));
  const place=$("place").value,kind=$("kind").value,date=$("date").value;
  const rows=data.timeline.filter(e=>
    (!chosen.size||chosen.has(e.npc))&&
    (!place||place===":"+e.location||place===":"+e.destination)&&
    (!kind||kind===":"+e.kind)&&
    (!date||date===":"+day(e.at)));
  $("count").textContent=rows.length?rows.length+" events · Newest first":"No events match yet.";
  $("feed").replaceChildren(...rows.slice(-limit).reverse().map(e=>{
    const row=node("article"),time=node("time",stamp(e.at)),copy=node("div");
    time.dateTime=e.at;
    time.append(node("small",shortDate(e.at)));
    const who=data.residents.find(p=>p.id===e.npc)?.name||"Greyhaven";
    const destination=e.destination!=null&&e.destination!==e.location?" → "+placeName(e.destination):"";
    copy.append(node("strong",e.kind),node("small",who+" · "+placeName(e.location)+destination),node("h3",e.summary));
    if(e.outcome&&e.outcome!==e.summary)copy.append(node("p",e.outcome));
    row.append(time,copy);
    return row;
  }));
  $("more").hidden=rows.length<=limit;
}
function resetPage(){limit=60;filter()}
for(const key of ["date","kind","place"])$(key).onchange=resetPage;
$("clear").onclick=()=>{
  chosen.clear();
  for(const key of ["date","kind","place"])$(key).value="";
  resetPage();
};
$("more").onclick=()=>{limit+=60;filter()};
function render(){
  const {hours,duration,status}=data.experiment;
  $("status").textContent=status;
  $("status").dataset.status=status;
  $("time").textContent=day(data.now)+" · "+stamp(data.now)+" world time · "+data.sky.phase;
  document.body.dataset.phase=data.sky.phase;
  const total=Math.ceil(duration/24);
  $("day").textContent="Day "+Math.min(total,Math.floor(hours/24)+1)+" of "+total;
  $("hours").textContent=hours+" / "+duration+" hours";
  $("progress").max=duration;
  $("progress").value=hours;
  const roster=$("roster");
  for(const [index,p] of data.residents.entries()){
    let button=roster.children[index];
    if(!button){
      button=node("button");
      button.onclick=()=>{
        const id=button.dataset.id;
        if(!chosen.delete(id))chosen.add(id);
        resetPage();
      };
      roster.append(button);
    }
    button.dataset.id=p.id;
    const icon=node("img"),copy=node("span");
    icon.alt="";
    icon.src=p.portrait||"/static/portraits/1.svg";
    copy.append(node("b",p.name),node("small",p.role+" · "+placeName(p.location)),node("small",(p.busy?"Thinking…":p.state)+" · "+Math.round(p.fatigue)+"% fatigue"));
    button.replaceChildren(icon,copy);
  }
  while(roster.childElementCount>data.residents.length)roster.lastChild.remove();
  options("place","All locations",data.places.map(p=>[p.id,p.name]));
  options("kind","All activities",[...new Set(data.timeline.map(e=>e.kind))].sort().map(k=>[k,k]));
  options("date","All dates",[...new Set(data.timeline.map(e=>day(e.at)))].sort().map(k=>[k,k]));
  filter();
}
async function refresh(){
  try{
    const response=await fetch("/watch/state",{cache:"no-store"});
    if(!response.ok)throw Error();
    const raw=await response.text();
    if(raw!==previous){
      data=JSON.parse(raw);
      render();
      previous=raw;
    }
  }catch{
    previous=null;
    $("status").textContent="Reconnecting";
    $("status").dataset.status="offline";
  }finally{setTimeout(refresh,3000)}
}
refresh();
