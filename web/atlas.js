"use strict";
const Atlas=(()=>{
  function describe(row){
    if(!row)return "—";
    return [row.passage,...row.path.map(x=>x[1]),...(row.carriers||[]).map(x=>x[1]),row.qty?"× "+row.qty:""].filter(Boolean).join(" › ");
  }
  function mount(body,fetchMap){
    body.innerHTML=`
      <div class="row"><small id="map-time" role="status">Loading positions…</small><small>Schematic routes · World time</small></div>
      <section id="map-filter">
        <label>Show<select id="map-kind"><option value="">All types</option><option>NPC</option><option>Player</option><option>Vehicle</option><option>Object</option><option>Supply</option></select></label>
        <label>Location<select id="map-site"></select></label>
        <label>Find by name<input type="search" id="map-search" placeholder="Character, object or vehicle"></label>
        <label>Follow<select id="map-focus"></select></label>
      </section>
      <div class="atlas-sea"><div id="map-chart"></div></div>
      <div id="map-sailing" class="stack"></div>
      <section class="stack" id="map-roster"></section>
      <section class="card stack"><h2>Travel history</h2>
      <div class="inline"><label>From<input type="datetime-local" id="map-from"></label><label>Through<input type="datetime-local" id="map-until"></label></div>
      <small id="map-note"></small><div id="map-trail"></div><button id="map-more">Older records</button></section>`;
    const el=id=>body.querySelector("#map-"+id);
    const kind=el("kind"),site=el("site"),search=el("search"),focus=el("focus");
    let state,history=[],limit=30,clock,stamp,busy=false;
    const node=(tag,text,cls="")=>{const n=document.createElement(tag);n.className=cls;n.textContent=text;return n};
    function select(box,choices){
      const value=box.value;
      if(box.dataset.key===JSON.stringify(choices))return;
      box.dataset.key=JSON.stringify(choices);
      box.replaceChildren(...choices.map(([k,label])=>new Option(label,k)));
      if(choices.some(([k])=>k===value))box.value=value;
    }
    function hub(row){
      if(row?.voyage)return null;
      return row?.path[0]?.[0]??"";
    }
    function atSite(row){
      return !site.value||row?.path.some(([k])=>"p:"+k===site.value);
    }
    function local(at){
      const parts=Object.fromEntries(clock.formatToParts(new Date(at)).map(p=>[p.type,p.value]));
      return parts.year+"-"+parts.month+"-"+parts.day+"T"+parts.hour+":"+parts.minute;
    }
    function label(key,row){
      return row.name+(row.kind==="Object"?" · "+key.slice(-6):row.kind==="Supply"?" · "+row.carriers[0][1]:"");
    }
    function chart(current,trail){
      const board=el("chart"),w=board.clientWidth||340;
      const ports=new Map(state.places.filter(p=>!p.parent&&!p.vehicle).map(p=>[p.id,p.name]));
      const square=Object.values(state.current).find(r=>r.path[0]?.[0]==="");
      if(square||!ports.size||state.routes.some(r=>!r.origin||!r.destination))ports.set("",square?.path[0][1]||"Town Square");
      const cols=ports.size===1?1:Math.max(2,Math.min(Math.floor(w/170),Math.ceil(Math.sqrt(ports.size))));
      const h=Math.ceil(ports.size/cols)*150,points=new Map();
      board.style.height=h+"px";
      const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
      svg.setAttribute("width","100%");svg.setAttribute("height",h);
      board.replaceChildren(svg);
      let i=0;
      for(const key of ports.keys()){
        points.set(key,[(i%cols+.5)*w/cols,(Math.floor(i/cols)+.5)*150]);i++;
      }
      function line(a,b,active){
        if(!a||!b)return;
        const path=document.createElementNS(svg.namespaceURI,"line");
        for(const [k,v] of Object.entries({x1:a[0],y1:a[1],x2:b[0],y2:b[1]}))path.setAttribute(k,v);
        path.setAttribute("class",active?"traced":"route");svg.append(path);
      }
      function top(id){
        const seen=new Set();
        while(!seen.has(id)){
          seen.add(id);
          const p=state.places.find(p=>p.id===id);
          if(!p?.parent)return id;
          id=p.parent;
        }
      }
      const visited=new Set();
      for(const r of state.routes)line(points.get(top(r.origin)),points.get(top(r.destination)),false);
      if(focus.value)for(const e of trail){
        const a=e.origin,b=e.destination;
        if(a)visited.add(hub(a));if(b)visited.add(hub(b));
        const v=b?.voyage||a?.voyage;
        if(v)line(points.get(top(v.origin)),points.get(top(v.destination)),true);
        else if(a&&b&&hub(a)!==hub(b)&&e.seq)line(points.get(hub(a)),points.get(hub(b)),true);
      }
      function pin(x,y,title,sub,cls,click){
        const b=node("button","","atlas-pin "+cls);b.type="button";
        b.style.left=x+"px";b.style.top=y+"px";
        b.append(node("strong",title),node("small",sub));b.onclick=click;board.append(b);
      }
      for(const [key,name] of ports){
        const here=current.filter(([,p])=>hub(p)===key);
        const text=here.length===1?here[0][1].name:here.length+" shown";
        pin(...points.get(key),name,text,here.length?"populated":visited.has(key)?"visited":"",
          ()=>{site.value=site.value==="p:"+key?"":"p:"+key;reset()});
      }
      const fleet=el("sailing");
      fleet.replaceChildren();
      const afloat=new Map();
      for(const [k,p] of current)if(p.voyage)afloat.set(p.path[0][0],p);
      for(const [key,p] of afloat){
        const j=p.voyage,a=points.get(top(j.origin)),b=points.get(top(j.destination));
        const f=Math.min(1,Math.max(0,(Date.parse(state.at)-Date.parse(j.start))/(Date.parse(j.end)-Date.parse(j.start))));
        if(a&&b){
          const dot=document.createElementNS(svg.namespaceURI,"circle");
          dot.setAttribute("cx",a[0]+(b[0]-a[0])*f);
          dot.setAttribute("cy",a[1]+(b[1]-a[1])*f);
          dot.setAttribute("r",6);dot.setAttribute("fill","var(--gold)");svg.append(dot);
        }
        const trip=node("button","","atlas-trip");
        trip.append(node("strong",p.path[0][1].split(" to ")[0]+" · "+p.passage),
          node("small",local(j.start).replace("T"," ")+" → "+local(j.end).replace("T"," ")));
        const track=node("progress","");track.value=f;track.max=1;track.setAttribute("aria-label","Journey progress");
        trip.append(track);trip.onclick=()=>follow("vehicle:"+key);fleet.append(trip);
      }
    }
    function follow(id){
      site.value=kind.value=search.value="";focus.value="";render();
      focus.value=id;reset();
    }
    function reset(){limit=30;render()}
    function render(){
      if(!state)return;
      const entries=Object.entries(state.current);
      const known=new Map(entries);
      for(const e of history)if(!known.has(e.subject)&&e.seq)known.set(e.subject,e.destination||e.origin);
      select(site,[["","All locations"],["p:","Town Square"],...state.places.map(p=>["p:"+p.id,p.name])]);
      const match=(k,p)=>(!kind.value||p.kind===kind.value)&&label(k,p).toLowerCase().includes(search.value.trim().toLowerCase());
      const options=[...known].filter(([k,p])=>match(k,p)).map(([k,p])=>[k,label(k,p)]).sort((a,b)=>a[1].localeCompare(b[1]));
      select(focus,[["","Everyone and everything"],...options]);
      const selected=focus.value;
      const current=entries.filter(([k,p])=>(selected?k===selected:match(k,p))&&atSite(p));
      const from=el("from").value,to=el("until").value;
      const trail=history.filter(e=>{
        const row=known.get(e.subject);
        if(selected?e.subject!==selected:!row||!match(e.subject,row))return false;
        if(!atSite(e.origin)&&!atSite(e.destination))return false;
        if(from&&local(e.at)<from||to&&local(e.at)>to)return false;
        return true;
      });
      chart(current,trail);
      const roster=el("roster");roster.replaceChildren();
      if(selected){
        const route=node("div","","atlas-stops"),stops=new Map();
        for(const e of trail){
          for(const row of [e.origin,e.destination])if(row){
            const name=row.passage||row.path.at(-1)?.[1];
            if(name&&!stops.has(name))stops.set(name,stops.size+1);
          }
        }
        for(const [name,n] of stops)route.append(node("span",n+" · "+name));
        if(stops.size)roster.append(node("h3","Places and passages · First visit order"),route);
      }
      function group(title,rows){
        const box=node("div","","atlas-list");
        for(const [k,p] of rows){
          const b=node("button","","atlas-row");b.type="button";
          b.append(node("small",p.kind),node("strong",label(k,p)),node("span",describe(p)));
          if(p.voyage)b.append(node("small","Due "+local(p.voyage.end).replace("T"," ")));
          b.onclick=()=>follow(selected===k?"":k);
          box.append(b);
        }
        roster.append(node("h3",title+" · "+rows.length),box);
      }
      current.sort(([a,p],[b,q])=>describe(p).localeCompare(describe(q)));
      group("Live positions",current);
      if(selected.startsWith("vehicle:")){
        const aboard=entries.filter(([k,p])=>k!==selected&&p.path.some(([id])=>"vehicle:"+id===selected));
        group("Passengers and cargo",aboard);
      }else if(selected){
        const held=entries.filter(([,p])=>p.carriers?.some(([k])=>k===selected));
        if(held.length)group("Carried inside",held);
      }
      el("note").textContent=trail.length+" records · Full tracking since "+local(state.start).replace("T"," ")+". Earlier entries cover recorded NPC moves and vehicle journeys only.";
      const log=el("trail");log.replaceChildren();
      for(const e of trail.slice(-limit).reverse()){
        const row=node("div","","atlas-event"),obj=known.get(e.subject);
        const date=node("small",local(e.at).replace("T"," ")+" · "+e.cause);
        row.append(date,node("strong",obj?label(e.subject,obj):"Former resident"),node("span",describe(e.origin)+" → "+describe(e.destination)));
        log.append(row);
      }
      el("more").hidden=trail.length<=limit;
      el("time").textContent="Live · "+local(state.at).replace("T"," ")+" · "+state.timezone;
    }
    for(const input of [kind,site,focus,el("from"),el("until")])input.onchange=reset;
    search.oninput=reset;
    el("more").onclick=()=>{limit+=50;render()};
    body.refresh=async()=>{
      if(busy||!body.isConnected)return;
      busy=true;
      try{
        const count=state?.count||0,next=await fetchMap(count);
        if(!body.isConnected)return;
        if(!count)history=[...next.earlier];
        history.push(...next.events);
        state=next;
        clock=new Intl.DateTimeFormat("en-GB",{timeZone:state.timezone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
        const key=JSON.stringify([state.at.slice(0,16),next.count,el("chart").clientWidth,next.current,next.places,next.routes]);
        if(stamp!==key){stamp=key;render()}
      }catch(error){el("time").textContent="Map refresh failed · "+error.message;stamp=null}
      finally{busy=false}
    };
    const observer=new ResizeObserver(()=>{
      if(!body.isConnected)observer.disconnect();
      else if(state&&stamp&&el("chart").clientWidth!==JSON.parse(stamp)[2]){stamp=null;render()}
    });
    observer.observe(el("chart"));
    body.refresh();
  }
  return {mount,describe};
})();
