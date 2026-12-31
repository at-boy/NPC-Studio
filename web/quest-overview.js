"use strict";
const QuestOverview=(()=>{
  function el(tag,text="",cls=""){
    const e=document.createElement(tag);
    e.className=cls;
    e.textContent=text;
    return e;
  }
  function button(label,fn,cls=""){
    const b=el("button",label,cls);
    b.type="button";b.onclick=fn;
    return b;
  }
  const label=s=>s[0].toUpperCase()+s.slice(1);
  const badge=s=>el("span",label(s),"qo-badge qo-"+s);
  const hour=h=>"Hour "+Number(h.toFixed(2));
  function characterQuests(nodes,actor,role){
    if(!actor)return nodes;
    return nodes.flatMap(n=>{
      if(role!=="received"&&n.giverId===actor)return [n];
      if(role==="given")return [];
      const records=n.records.filter(q=>q.assignee===actor);
      if(!records.length)return [];
      // A commission can still be open while this person's assignment is completed.
      const status=records.every(q=>q.status===records[0].status)?records[0].status:"mixed";
      return [{...n,records,status}];
    });
  }
  function matches(n,filters){
    return (!filters.status||filters.status===n.status)
      &&(!filters.source||filters.source===n.source)
      &&(!filters.chain||filters.chain===n.chain)
      &&(!filters.query||[n.title,n.giver,n.chain,...n.people,...n.steps,...n.conditions]
        .join(" ").toLowerCase().includes(filters.query.trim().toLowerCase()));
  }
  function details(box,n,nodes,data,select,openCommission){
    const head=el("div","","qo-line");
    head.append(badge(n.status),el("small",[n.source,n.chain,n.crossCity?"Cross-city":""].filter(Boolean).join(" · ")));
    box.append(head,el("h3",n.title),el("p","Given by "+n.giver));
    if(n.starts!=null){
      const start=data.world.experiment?.start;
      function at(h){
        if(!start)return hour(h);
        const date=new Date(Date.parse(start)+h*3600000);
        return hour(h)+" · "+date.toLocaleString("en-GB",{timeZone:data.world.timezone,day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"});
      }
      box.append(el("small","Opens "+at(n.starts)+"   /   Closes "+at(n.expires)));
    }
    function list(title,lines,tag="ul",cls=""){
      if(!lines.length)return;
      const group=el("div","",cls),items=el(tag);
      for(const line of lines)items.append(el("li",line));
      group.append(el("strong",title),items);box.append(group);
    }
    list("Checks and warnings",n.blockers,"ul","qo-alert");
    for(const [title,keys] of [["Requires completion of",n.requires],["Unlocks",n.unlocks]]){
      if(!keys.length)continue;
      const group=el("div","","qo-links");
      group.append(el("strong",title));
      for(const id of keys){
        const target=nodes.find(x=>x.id===id);
        group.append(target?button(target.title+" · "+label(target.status),()=>select(id)):el("small","Missing prerequisite"));
      }
      box.append(group);
    }
    list("Activation conditions",n.conditions.filter(line=>!line.startsWith("Requires · ")));
    list("Objectives",n.steps,"ol");
    box.append(el("strong","Journal · "+n.records.length));
    if(!n.records.length)box.append(el("small","No offers or assignments yet."));
    for(const q of n.records){
      const name=data.quest_options.people.find(x=>x.id===q.assignee)?.name||"Former character";
      const progress=el("div","","qo-record");
      progress.append(el("p",name+" · "+QuestBook.statusLabel(q)+" · "+q.index+"/"+q.steps.length+" steps"));
      const meter=el("progress");
      meter.max=q.steps.length||1;meter.value=q.index;
      meter.setAttribute("aria-label",name+" completed steps");
      progress.append(meter);
      const event=q.history?.at(-1);
      if(event)progress.append(el("small",event.text));
      box.append(progress);
    }
    if(n.id.startsWith("c:"))box.append(button("Inspect commission",()=>openCommission(n.id.slice(2))));
  }

  function mount(panel,openCommission){
    const root=el("section","","qo"),header=el("div","","qo-line"),clock=el("small");
    header.append(el("h2","Quest overview"),clock);
    const totals=el("div","","qo-totals"),filters={status:"",query:"",source:"",chain:""};
    const controls=el("div","","qo-controls");
    function field(key,title,tag){
      const wrap=el("label",title),input=el(tag);
      input.oninput=()=>{filters[key]=input.value;draw()};
      wrap.append(input);controls.append(wrap);
      return input;
    }
    const query=field("query","Search quests and characters","input");
    query.type="search";query.placeholder="Title, name or objective";
    const source=field("source","Source","select"),chain=field("chain","Storyline","select");
    const actor=field("actor","Character","select"),role=field("role","Quest role","select");
    role.append(new Option("Received","received"),new Option("Quest giver","given"),new Option("Either role","both"));
    actor.id="qo-character";role.id="qo-role";
    actor.oninput=role.oninput=()=>{scope();draw()};
    function clear(){
      actor.value="";role.value="received";
      query.value=source.value=chain.value="";
      filters.query=filters.source=filters.chain=filters.status="";
      scope();
    }
    controls.append(button("Clear filters",()=>{clear();draw()}));
    const grid=el("div","","qo-grid"),left=el("div","","qo-left"),right=el("div","","qo-right");
    const count=el("small"),list=el("div","","qo-list"),tree=el("div"),card=el("article","","qo-detail");
    count.setAttribute("role","status");
    left.append(count,list);right.append(el("h3","Dependency tree"),tree,card);grid.append(left,right);
    const explanation=el("p","","hint");
    root.append(header,explanation,totals,controls,grid);
    panel.append(root);
    let allNodes=[],nodes=[],selected="",data,last="";
    function select(id,fromList=false){
      selected=id;
      if(!nodes.some(n=>n.id===id&&matches(n,filters)))clear();
      draw({reveal:true,fromList});
    }
    function draw({reveal=false,fromList=false,poll=false}={}){
      for(const b of totals.children)b.setAttribute("aria-pressed",filters.status===b.value);
      const rows=nodes.filter(n=>matches(n,filters));
      count.textContent=rows.length+" of "+nodes.length+" quests";
      const n=rows.find(n=>n.id===selected)||rows.find(n=>n.requires.length||n.unlocks.length)||rows[0];
      const preserveScroll=poll&&n?.id===selected;
      selected=n?.id||"";
      const top=list.scrollTop;
      list.replaceChildren();card.replaceChildren();
      right.hidden=!n;
      if(!n){list.append(el("p","No matching quests."));return}
      let active;
      for(const row of rows){
        const b=button("",()=>select(row.id,true));
        b.append(el("span",row.title),badge(row.status),el("small",row.giver));
        b.setAttribute("aria-pressed",row===n);
        if(row===n)active=b;
        list.append(b);
      }
      list.scrollTop=top;
      if(!preserveScroll&&(active.offsetTop<list.scrollTop||active.offsetTop+active.offsetHeight>list.scrollTop+list.clientHeight))
        list.scrollTop=active.offsetTop;
      QuestTree.render(tree,allNodes,n.id,select);
      details(card,n,allNodes,data,select,openCommission);
      if(reveal){
        if(fromList)active.focus({preventScroll:true});
        if(right.getBoundingClientRect().top<0||window.matchMedia("(max-width:760px)").matches)
          right.scrollIntoView({block:"start"});
      }
    }
    function scope(){
      role.disabled=!actor.value;
      nodes=characterQuests(allNodes,actor.value,role.value);
      const available=nodes.filter(n=>n.status==="available");
      const discoveries=available.filter(n=>n.source==="Discovery").length;
      explanation.textContent=actor.value?
        (role.value==="received"?"Showing personal journal statuses, including pending offers.":
          "Quest givers include commissions still waiting to be offered.")+
          " The tree keeps related quests visible. Following a link outside the filter clears it.":
        "Each quest counts once, including unissued commissions."+
        (discoveries?" Of "+available.length+" available, "+discoveries+" require reading or examining an object.":"");
      totals.replaceChildren();
      const statuses=new Set(["","active","available","blocked","scheduled","completed",...nodes.map(n=>n.status)]);
      if(!statuses.has(filters.status))filters.status="";
      for(const key of statuses){
        const b=button("",()=>{filters.status=key;draw()},"qo-"+key);
        b.value=key;
        b.append(el("strong",key?nodes.filter(n=>n.status===key).length:nodes.length),el("span",key?label(key):"All quests"));
        totals.append(b);
      }
      for(const [key,input,title] of [["source",source,"All sources"],["chain",chain,"All storylines"]]){
        const values=[...new Set(nodes.map(n=>n[key]).filter(Boolean))].sort();
        input.replaceChildren(new Option(title,""),...values.map(v=>new Option(v,v)));
        if(!values.includes(filters[key]))filters[key]="";
        input.value=filters[key];
      }
    }
    return next=>{
      data=next;
      clock.textContent="World hour "+data.phase18.hours;
      const fresh=QuestData.build(data);
      const people=data.quest_options.people;
      const signature=JSON.stringify([fresh,people]);
      if(last===signature)return;
      last=signature;allNodes=fresh;
      const focus=list.contains(document.activeElement);
      const pressed=totals.contains(document.activeElement)?document.activeElement.value:null;
      const id=actor.value;
      const sorted=[...people].sort((a,b)=>a.name.localeCompare(b.name));
      actor.replaceChildren(new Option("All characters",""),...sorted.map(p=>
        new Option(p.name+" · "+(p.kind==="npc"?"NPC":"Player"),p.id)));
      if(people.some(p=>p.id===id))actor.value=id;
      scope();
      draw({poll:true});
      if(pressed!==null)[...totals.children].find(b=>b.value===pressed)?.focus({preventScroll:true});
      if(focus)list.querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
    };
  }
  return {mount,matches,characterQuests};
})();
