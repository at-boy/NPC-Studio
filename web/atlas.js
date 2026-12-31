"use strict";
const Atlas=(()=>{
  function describe(row){
    if(!row)return "—";
    return [row.passage,...row.path.map(x=>x[1]),...(row.carriers||[]).map(x=>x[1]),row.qty?"× "+row.qty:""].filter(Boolean).join(" › ");
  }
  // Keep the live snapshot intact. Each event records the position after the action.
  function indexHistory(rows){
    const traces=new Map(),early=new Map();
    for(const event of rows){
      const index=event.seq?traces:early;
      if(!index.has(event.subject))index.set(event.subject,[]);
      index.get(event.subject).push(event);
    }
    for(const index of [traces,early])for(const events of index.values())
      events.sort((a,b)=>Date.parse(a.at)-Date.parse(b.at)||(a.seq||0)-(b.seq||0));
    return {traces,early};
  }
  function position(events,at){
    let lo=0,hi=events.length;
    while(lo<hi){
      const mid=(lo+hi)>>1;
      if(Date.parse(events[mid].at)<=at)lo=mid+1;else hi=mid;
    }
    return lo?events[lo-1].destination:events[0].origin;
  }
  function replay(state,index,at){
    if(at>=Date.parse(state.start)){
      const rows=new Map(Object.entries(state.current));
      for(const [key,events] of index.traces){
        const row=position(events,at);
        if(row)rows.set(key,row);else rows.delete(key);
      }
      return rows;
    }
    // Before detailed tracking, use recorded NPC endpoints and journey times only.
    const rows=new Map(),places=new Map(state.places.map(p=>[p.id,p]));
    function path([id,name]){
      const result=[[id,name]],seen=new Set([id]);
      let p=places.get(id);
      while(p?.parent&&!seen.has(p.parent)&&!p.vehicle){
        p=places.get(p.parent);
        if(!p)break;
        result.unshift([p.id,p.name]);seen.add(p.id);
      }
      return result;
    }
    for(const [key,events] of index.early){
      if(!key.startsWith("vehicle:"))continue;
      const row=position(events,at),id=key.slice(8),name=places.get(id)?.name||"Vehicle";
      const route=row.voyage?row:{path:[...path(row.path[0]),[id,name]]};
      rows.set(key,{kind:"Vehicle",name,...route});
    }
    for(const [key,events] of index.early){
      if(!key.startsWith("person:"))continue;
      const row=position(events,at),legs=path(row.path[0]);
      const aboard=rows.get("vehicle:"+legs[0][0]);
      const name=state.current[key]?.name||index.traces.get(key)?.[0]?.origin?.name||"Former resident";
      rows.set(key,{...aboard,kind:"NPC",name,path:aboard?[...aboard.path,...legs.slice(1)]:legs});
    }
    return rows;
  }
  // Count each recorded character once at the site and each enclosing location.
  // A vessel underway starts its own path, independent of either port.
  function population(positions){
    const totals=new Map();
    for(const row of positions.values()){
      if(row.kind!=="NPC"&&row.kind!=="Player")continue;
      for(const [id] of row.path){
        if(!totals.has(id))totals.set(id,{NPC:0,Player:0});
        totals.get(id)[row.kind]++;
      }
    }
    return totals;
  }
  function dayMinute(clock,at){
    const parts=Object.fromEntries(clock.formatToParts(new Date(at)).map(p=>[p.type,p.value]));
    return parts.year+"-"+parts.month+"-"+parts.day+"T"+parts.hour+":"+parts.minute;
  }
  // datetime-local carries no offset. Resolve the world clock independently of the phone's zone.
  function worldTime(clock,value){
    const desired=Date.parse(value+"Z");
    let at=desired;
    for(let i=0;i<4&&Number.isFinite(at);i++){
      const shown=dayMinute(clock,at);
      if(shown===value)return at;
      at+=desired-Date.parse(shown+"Z");
    }
    return NaN;
  }
  function mount(body,fetchMap,start){
    body.innerHTML=`
      <div class="row"><small id="map-time" role="status">Loading positions…</small><small>Schematic routes · World time</small></div>
      <section id="map-filter">
        <label>Show<select id="map-kind"><option value="">All types</option><option>NPC</option><option>Player</option><option>Vehicle</option><option>Object</option><option>Supply</option></select></label>
        <label>Location<select id="map-site"></select></label>
        <label>Find by name<input type="search" id="map-search" placeholder="Character, object or vehicle"></label>
        <label>Add to selection<select id="map-focus"></select></label>
      </section>
      <div class="inline" id="map-chips"></div>
      <section class="atlas-play">
        <div class="atlas-period">
          <label>From<input type="datetime-local" id="map-from"></label>
          <label>Through<input type="datetime-local" id="map-until"></label>
          <label>Speed<select id="map-speed"><option value="1">1 min / sec</option><option value="5">5 min / sec</option><option value="15">15 min / sec</option><option value="30" selected>30 min / sec</option><option value="60">1 hour / sec</option></select></label>
        </div>
        <div class="inline"><button id="map-play" class="primary">▶ Play</button><button id="map-live">Return to live</button><strong id="map-cursor"></strong></div>
        <input id="map-seek" aria-label="Replay world time" type="range" min="0" max="1" value="1" step="1">
        <small id="map-coverage"></small>
      </section>
      <div class="row"><strong id="map-title">World</strong><button id="map-back" hidden>All locations</button></div>
      <small>Character totals include NPCs and players in nested locations, even when filters hide them.</small>
      <div class="atlas-sea"><div id="map-chart"></div></div>
      <div id="map-sailing" class="stack"></div>
      <section class="stack" id="map-roster"></section>
      <section class="card stack"><h2>Travel history</h2>
      <small id="map-note"></small><div id="map-trail"></div><button id="map-more">Older records</button></section>
`;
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
      return row?row.path[0]?.[0]??"":null;
    }
    function atSite(row){
      return !site.value||row?.path.some(([k])=>"p:"+k===site.value);
    }
    const local=at=>dayMinute(clock,at);
    function label(key,row){
      return row.name+(row.kind==="Object"?" · "+key.slice(-6):row.kind==="Supply"?" · "+row.carriers[0][1]:"");
    }
    function chart(current,trail,positions){
      const board=el("chart"),w=board.clientWidth||340;
      const zoom=site.value?site.value.slice(2):null;
      const places=new Map(state.places.map(p=>[p.id,p]));
      const ports=new Map(),edges=[];
      const children=new Map();
      for(const p of state.places){
        if(p.vehicle)continue;
        if(!p.parent){if(zoom===null)ports.set(p.id,p.name);continue}
        if(!children.has(p.parent))children.set(p.parent,[]);
        children.get(p.parent).push(p.id);
      }
      for(const [key,p] of positions)if(key.startsWith("vehicle:")&&!p.voyage){
        const parent=p.path.at(-2)?.[0]??"";
        if(!children.has(parent))children.set(parent,[]);
        children.get(parent).push(key.slice(8));
      }
      const root=[...positions.values()].find(r=>r.path[0]?.[0]==="")?.path[0][1]||"Town Square";
      const placeName=id=>id===""?root:places.get(id)?.name||positions.get("vehicle:"+id)?.name||"Former location";
      if(zoom!==null){
        function add(id){
          if(ports.has(id))return;
          ports.set(id,placeName(id));
          for(const child of children.get(id)||[]){edges.push([id,child]);add(child)}
        }
        add(zoom);
      }else if(!ports.size||children.has("")||[...positions.values()].some(p=>p.path[0][0]==="")||state.routes.some(r=>!r.origin||!r.destination))ports.set("",root);
      el("title").textContent=zoom===null?"World · Select a location to explore":placeName(zoom)+" · Inside";
      el("back").hidden=zoom===null;
      el("back").onclick=()=>{site.value="";reset()};
      const pinId=row=>zoom===null?hub(row):row?.path.at(-1)?.[0];
      const cols=ports.size===1?1:Math.max(2,Math.min(Math.floor(w/170),Math.ceil(Math.sqrt(ports.size))));
      const pitch=174,h=Math.ceil(ports.size/cols)*pitch,points=new Map();
      board.style.height=h+"px";
      board.style.setProperty("--atlas-width",Math.min(155,w/cols-14)+"px");
      const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
      svg.setAttribute("width","100%");svg.setAttribute("height",h);
      board.replaceChildren(svg);
      let i=0;
      for(const key of ports.keys()){
        points.set(key,[(i%cols+.5)*w/cols,(Math.floor(i/cols)+.5)*pitch]);i++;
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
      for(const [a,b] of edges)line(points.get(a),points.get(b),false);
      if(zoom===null)for(const r of state.routes)line(points.get(top(r.origin)),points.get(top(r.destination)),false);
      if(selected.size)for(const e of trail){
        const a=e.origin,b=e.destination;
        if(a)visited.add(pinId(a));if(b)visited.add(pinId(b));
        const v=b?.voyage||a?.voyage;
        if(v)line(points.get(top(v.origin)),points.get(top(v.destination)),true);
        else if(a&&b&&pinId(a)!==pinId(b))line(points.get(pinId(a)),points.get(pinId(b)),true);
      }
      const numbers=new Map([...selected].map((id,i)=>[id,i+1]));
      function marks(entries){
        return entries.map(([id])=>numbers.get(id)).filter(Boolean).sort((a,b)=>a-b).map(i=>"●"+i).join(" ");
      }
      const totals=population(positions);
      function headcount(key){
        const {NPC:n,Player:p}=totals.get(key)||{NPC:0,Player:0};
        const total=n+p;
        const count=node("span",total+(total===1?" character":" characters"),"atlas-count");
        count.append(node("span",n+(n===1?" NPC":" NPCs")+" · "+p+(p===1?" player":" players")));
        return count;
      }
      function pin(key,x,y,title,sub,cls,click){
        const b=node("button","","atlas-pin "+cls);b.type="button";
        b.style.left=x+"px";b.style.top=y+"px";
        b.append(node("strong",title),headcount(key),node("small",sub));b.onclick=click;board.append(b);
      }
      for(const [key,name] of ports){
        const here=current.filter(([,p])=>pinId(p)===key);
        const text=here.length===1?here[0][1].name:here.length&&selected.size?marks(here):here.length+" shown";
        const count=children.get(key)?.length||0;
        pin(key,...points.get(key),name,text+(count?" · "+count+(count===1?" place":" places"):""),here.length?"populated":visited.has(key)?"visited":"",
          ()=>{site.value=site.value==="p:"+key?"":"p:"+key;reset()});
      }
      const fleet=el("sailing");
      fleet.replaceChildren();
      const afloat=new Map();
      for(const [k,p] of current)if(p.voyage)afloat.set(p.path[0][0],p);
      for(const [key,p] of afloat){
        const j=p.voyage,a=points.get(top(j.origin)),b=points.get(top(j.destination));
        const f=Math.min(1,Math.max(0,(frame-Date.parse(j.start))/(Date.parse(j.end)-Date.parse(j.start))));
        if(a&&b){
          const dot=document.createElementNS(svg.namespaceURI,"circle");
          dot.setAttribute("cx",a[0]+(b[0]-a[0])*f);
          dot.setAttribute("cy",a[1]+(b[1]-a[1])*f);
          dot.setAttribute("r",6);dot.setAttribute("fill","var(--gold)");svg.append(dot);
        }
        const trip=node("button","","atlas-trip");
        const passengers=marks(current.filter(([,row])=>row.voyage&&row.path[0][0]===key));
        trip.append(node("strong",[passengers,p.path[0][1].split(" to ")[0],p.passage].filter(Boolean).join(" · ")),
          headcount(key),node("small",local(j.start).replace("T"," ")+" → "+local(j.end).replace("T"," ")));
        const track=node("progress","");track.value=f;track.max=1;track.setAttribute("aria-label","Journey progress");
        trip.append(track);trip.onclick=()=>follow("vehicle:"+key);fleet.append(trip);
      }
    }
    const selected=new Set();
    const seek=el("seek"),from=el("from"),until=el("until");
    let timer=null,cursor=null,index,earliest,frame,rangeStart,rangeEnd;
    function pause(){
      clearInterval(timer);timer=null;
      el("play").textContent="▶ Play";
    }
    function bounds(){
      if(!state)return false;
      const low=from.value?worldTime(clock,from.value):earliest;
      const high=until.value?worldTime(clock,until.value)+59999:Date.parse(state.at);
      rangeStart=Math.max(low,earliest);rangeEnd=Math.min(high,Date.parse(state.at));
      const valid=Number.isFinite(rangeStart)&&Number.isFinite(rangeEnd)&&rangeEnd>=rangeStart;
      seek.disabled=el("play").disabled=!valid;
      if(!valid){
        el("live").disabled=false;
        el("coverage").textContent="Choose a valid period within the recorded world time.";
        pause();return false;
      }
      seek.min=rangeStart;seek.max=rangeEnd;
      return true;
    }
    function jump(at){
      cursor=Math.min(rangeEnd,Math.max(rangeStart,at));
      if(cursor>=rangeEnd)pause();
      render();
    }
    function play(){
      if(timer){pause();return}
      if(!bounds())return;
      if(!until.value)until.value=local(state.at);
      if(cursor===null||cursor>=rangeEnd)jump(rangeStart);
      if(rangeEnd===rangeStart)return;
      el("play").textContent="Ⅱ Pause";
      timer=setInterval(()=>{
        if(!body.isConnected){pause();return}
        jump(cursor+Number(el("speed").value)*15000);
      },250);
    }
    el("play").onclick=play;
    seek.oninput=()=>{pause();jump(seek.valueAsNumber)};
    el("live").onclick=()=>{
      pause();cursor=null;from.value=local(earliest);until.value="";reset();
    };
    from.onchange=until.onchange=()=>{pause();if(bounds())jump(rangeStart)};
    function follow(id){
      if(!id)return;
      if(selected.has(id))selected.delete(id);else selected.add(id);
      focus.value="";kind.value=search.value="";reset();
    }
    function chips(known){
      const box=el("chips"),key=JSON.stringify([...selected]);
      if(box.dataset.key===key)return;
      box.dataset.key=key;box.replaceChildren();
      for(const id of selected){
        const name=known.has(id)?label(id,known.get(id)):"Former resident",b=node("button","●"+(box.childElementCount+1)+" "+name+" ×");
        b.setAttribute("aria-label","Remove "+name);
        b.onclick=()=>follow(id);box.append(b);
      }
      if(selected.size){
        const clear=node("button","Clear selection");
        clear.onclick=()=>{selected.clear();kind.value=search.value="";reset()};
        box.append(clear);
      }
    }
    function reset(){limit=30;render()}
    function render(){
      if(!bounds())return;
      frame=cursor??Date.parse(state.at);
      seek.value=frame;
      el("live").disabled=cursor===null;
      const live=cursor===null,early=frame<Date.parse(state.start);
      const positions=live?new Map(Object.entries(state.current)):replay(state,index,frame);
      const entries=[...positions],known=new Map(Object.entries(state.current));
      for(const e of history)if(!known.has(e.subject)&&e.seq)known.set(e.subject,e.destination||e.origin);
      for(const [id,p] of entries)if(!known.has(id))known.set(id,p);
      el("cursor").textContent=(live?"Live · ":"Replay · ")+local(frame).replace("T"," ");
      seek.setAttribute("aria-valuetext",el("cursor").textContent);
      const missing=[...selected].filter(k=>!positions.has(k)).map(k=>known.has(k)?label(k,known.get(k)):k);
      el("coverage").textContent=(early?"Earlier activity · Recorded NPC moves and vehicle journeys only. ":"")+
        (missing.length?"No position at this time for "+missing.join(", ")+". ":"")+
        "Full tracking from "+local(state.start).replace("T"," ")+".";
      select(site,[["","All locations"],["p:","Town Square"],...state.places.map(p=>["p:"+p.id,p.name])]);
      const match=(k,p)=>(!kind.value||p.kind===kind.value)&&label(k,p).toLowerCase().includes(search.value.trim().toLowerCase());
      const options=[...known].filter(([k,p])=>match(k,p)&&!selected.has(k)).map(([k,p])=>[k,label(k,p)]).sort((a,b)=>a[1].localeCompare(b[1]));
      select(focus,[["",selected.size?"Add another…":"Choose one or more…"],...options]);
      chips(known);
      const current=entries.filter(([k,p])=>(selected.size?selected.has(k):match(k,p))&&atSite(p));
      const trail=history.filter(e=>{
        const row=known.get(e.subject);
        if(selected.size?!selected.has(e.subject):!row||!match(e.subject,row))return false;
        if(!atSite(e.origin)&&!atSite(e.destination))return false;
        const t=Date.parse(e.at);
        return t>=rangeStart&&t<=Math.min(frame,rangeEnd);
      });
      chart(current,trail,positions);
      const roster=el("roster");roster.replaceChildren();
      if(selected.size){
        for(const id of selected){
          const route=node("div","","atlas-stops"),stops=new Map();
          for(const e of trail){
            if(e.subject!==id)continue;
            for(const row of [e.origin,e.destination])if(row){
              const name=row.passage||row.path.at(-1)?.[1];
              if(name&&!stops.has(name))stops.set(name,stops.size+1);
            }
          }
          for(const [name,n] of stops)route.append(node("span",n+" · "+name));
          if(stops.size&&known.has(id))roster.append(node("h3",label(id,known.get(id))+" · First visits"),route);
        }
      }
      function group(title,rows){
        const box=node("div","","atlas-list");
        for(const [k,p] of rows){
          const b=node("button","","atlas-row");b.type="button";
          b.append(node("small",p.kind),node("strong",label(k,p)),node("span",describe(p)));
          if(p.voyage)b.append(node("small","Due "+local(p.voyage.end).replace("T"," ")));
          b.onclick=()=>follow(k);
          box.append(b);
        }
        roster.append(node("h3",title+" · "+rows.length),box);
      }
      current.sort(([a,p],[b,q])=>describe(p).localeCompare(describe(q)));
      group(live?"Live positions":"Replay positions",current);
      for(const id of selected){
        if(!positions.has(id))continue;
        if(id.startsWith("vehicle:")){
          const aboard=entries.filter(([k,p])=>k!==id&&p.path.some(([key])=>"vehicle:"+key===id));
          group(positions.get(id).name+(early?" · Recorded passengers":" · Passengers and cargo"),aboard);
        }else{
          const held=entries.filter(([,p])=>p.carriers?.some(([k])=>k===id));
          if(held.length)group("Carried by "+positions.get(id).name,held);
        }
      }
      el("note").textContent=trail.length+" records through "+local(frame).replace("T"," ")+".";
      const log=el("trail");log.replaceChildren();
      for(const e of trail.slice(-limit).reverse()){
        const row=node("div","","atlas-event"),obj=known.get(e.subject);
        const date=node("small",local(e.at).replace("T"," ")+" · "+e.cause);
        row.append(date,node("strong",obj?label(e.subject,obj):"Former resident"),node("span",describe(e.origin)+" → "+describe(e.destination)));
        log.append(row);
      }
      el("more").hidden=trail.length<=limit;
      el("time").textContent="World clock · "+local(state.at).replace("T"," ")+" · "+state.timezone;
    }
    for(const input of [kind,site])input.onchange=reset;
    focus.onchange=()=>follow(focus.value);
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
        if(!count||next.events.length)index=indexHistory(history);
        earliest=Math.min(Date.parse(next.start),Date.parse(start||next.start),Date.parse(history[0]?.at||next.start));
        clock=new Intl.DateTimeFormat("en-GB",{timeZone:state.timezone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
        for(const input of [from,until]){
          input.min=local(earliest);input.max=local(state.at);
        }
        if(!from.value)from.value=local(earliest);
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
  return {mount,describe,indexHistory,replay,worldTime,population};
})();
