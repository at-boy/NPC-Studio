"use strict";
// Only the signed-in administrator receives this cross-character view.
const Investigation=(()=>{
  function el(tag,text="",cls=""){
    const e=document.createElement(tag);e.className=cls;e.textContent=text;return e;
  }
  function button(label,fn,cls=""){
    const b=el("button",label,cls);b.type="button";b.onclick=fn;return b;
  }
  const option=(id,name)=>({id,name});
  function checklist(parent,title,choices,explanation){
    const group=el("fieldset","","quest-recipients");
    group.append(el("legend",title),el("small",explanation));
    const list=el("div","","quest-people");
    const boxes=choices.map(c=>{
      const label=el("label"),b=el("input");
      b.type="checkbox";b.value=c.id;
      label.append(b,el("span",c.name));list.append(label);return b;
    });
    group.append(list);parent.append(group);
    return boxes;
  }
  const checked=boxes=>boxes.filter(b=>b.checked&&!b.disabled).map(b=>b.value);
  const title=c=>[c.chain,c.title].filter(Boolean).join(" · ");
  const info=f=>f.topic+" · "+f.text;
  const policies={first:"First to accept",individual:"Independent assignments",cooperative:"Shared progress"};
  function controls(box,o,field){
    const chain=field(box,"Quest chain (optional)");chain.maxLength=120;
    const giver=field(box,"Quest giver",[...o.keepers,option("admin","Administrator"),option("discovery","Discovery · read or examine an object")]);
    const hint=el("small","After saving, use Object discoveries to link this commission to one or more objects. Each finder can accept or decline.");
    box.append(hint);
    const required=field(box,"Obligation to offer",[
      option("no","At the giver’s discretion"),option("yes","Required duty · NPC chooses when to offer")
    ]);
    const policy=field(box,"Distribution",Object.entries(policies).map(([id,name])=>option(id,name)));
    const limit=field(box,"Maximum recipients");
    limit.type="number";limit.min=1;limit.max=100;limit.value=1;
    const audience=field(box,"Audience",[option("any","Any character"),option("npc","NPCs only"),option("player","Players only")]);
    const people=o.people.filter(p=>!p.support_only&&(p.kind==="player"||o.keepers.some(n=>n.id===p.id)));
    const eligible=checklist(box,"Eligible recipients",people,
      "Leave unselected for anyone in the audience. Administrator assignments require selected recipients.");
    const qualification=field(box,"Knowledge required to qualify",[
      option("","None"),...o.facts.filter(f=>!f.archived).map(f=>option(f.id,info(f)))
    ]);
    function update(){
      const direct=giver.value==="admin";
      policy.disabled=direct;
      if(direct)policy.value="individual";
      hint.hidden=giver.value!=="discovery";
      required.parentNode.hidden=direct||!hint.hidden;
      eligible.forEach((b,i)=>{
        b.disabled=b.value===giver.value||(audience.value!=="any"&&people[i].kind!==audience.value);
        b.parentNode.hidden=b.disabled;
        if(b.disabled)b.checked=false;
      });
      limit.disabled=direct||policy.value==="first";
      limit.min=policy.value==="cooperative"?2:1;
      if(direct)limit.value=checked(eligible).length;
      else if(policy.value==="first")limit.value=1;
      else if(+limit.value<+limit.min)limit.value=limit.min;
    }
    for(const input of [giver,policy,audience,...eligible])input.onchange=update;
    update();
    box.append(el("small","Set the offer window in world hours from the start. Current hour · "+o.hours));
    const times=el("div","","invest-fields");box.append(times);
    const starts=field(times,"Start hour"),expires=field(times,"Deadline hour");
    for(const n of [starts,expires]){n.type="number";n.min=0;n.step=0.5}
    starts.value=Math.floor(o.hours*2)/2;expires.value=+starts.value+72;
    const prereq=o.commissions.length?checklist(box,"Prerequisites",
      o.commissions.map(c=>option(c.id,title(c))),"These commissions must be resolved first."):[];
    return ()=>({chain:chain.value.trim(),giver:giver.value,required:!required.parentNode.hidden&&required.value==="yes",
      audience:audience.value,qualification:qualification.value,eligible:checked(eligible),policy:policy.value,
      limit:Number(limit.value),starts:Number(starts.value),expires:Number(expires.value),requires:checked(prereq)});
  }

  function matching(section,a,filters){
    const {actor="",query="",scope="",chain="",kind="",fact=""}=filters;
    const includes=txt=>String(txt||"").toLowerCase().includes(query.trim().toLowerCase());
    if(section==="commissions")return a.commissions.filter(c=>
      (!actor||actor===c.giver||c.eligible.includes(actor))&&(!filters.travel||c.cross_city)&&(!chain||c.chain===chain)&&includes(title(c))&&
      (!scope||(scope==="unissued"?!c.issued.length:scope==="blockers"?c.blockers.length:c.status===scope)));
    if(section==="knowledge")return a.facts.filter(f=>
      (!actor||f.holders.includes(actor))&&includes(info(f))&&
      (!scope||(scope==="archived"?f.archived:scope==="active"?!f.archived:scope==="conflicts"?f.conflict:scope==="source"?(actor?f.sources.includes(actor):f.sources.length):
        actor?a.beliefs[actor]?.[f.id]===scope:f.holders.some(id=>a.beliefs[id]?.[f.id]===scope))));
    return a.events.filter(e=>(!actor||[e.actor,e.target,e.other].includes(actor)||e.origins?.includes(actor))&&
      (!kind||e.kind===kind)&&(!fact||e.fact===fact)).reverse();
  }
  function neighbors(rows,c){
    return {
      incoming:rows.filter(r=>c.requires.includes(r.id)),
      outgoing:rows.filter(r=>r.requires.includes(c.id))
    };
  }
  function claimEditor(o,f,save){
    const box=el("div","","questbook");
    function field(title,value,length){
      const label=el("label",title),input=el(length>160?"textarea":"input");
      input.maxLength=length;input.value=value||"";
      label.append(input);box.append(label);return input;
    }
    const topic=field("Topic",f?.topic,160);
    const text=field("Account",f?.text,1000);text.rows=4;
    const label=el("label","Importance"),importance=el("select");
    for(const level of ["low","normal","high"])importance.append(new Option(level,level));
    importance.value=f?.importance||"normal";
    label.append(importance);box.append(label);
    const conflict=field("Conflict group (optional)",f?.conflict,120);
    const groups=el("datalist");groups.id="claim-groups";
    for(const key of new Set(o.facts.map(row=>row.conflict).filter(Boolean)))groups.append(new Option(key,key));
    conflict.setAttribute("list",groups.id);
    box.append(groups,el("small","Use the same group name to mark contradictory accounts. Characters see conflicts only when they know both accounts."));
    let holders=()=>({id:f.id});
    if(f){
      box.append(el("small","Editing updates this account for everyone who knows it. Its original sources stay fixed. For a different account, create new knowledge."));
    }else{
      const sources=checklist(box,"Original sources",o.people,"Leave empty for knowledge that starts in an object. Link it under Object discoveries after saving.");
      const initial=checklist(box,"Initially told",o.people,"These characters know the account from the original sources.");
      function update(){
        const roots=checked(sources);
        initial.forEach(b=>{
          b.disabled=!roots.length||roots.includes(b.value);
          if(b.disabled)b.checked=false;
        });
      }
      sources.forEach(b=>b.onchange=update);update();
      holders=()=>({sources:checked(sources),initial:checked(initial)});
    }
    box.append(button(f?"Save changes":"Create knowledge",()=>save({
      ...holders(),topic:topic.value.trim(),text:text.value.trim(),importance:importance.value,conflict:conflict.value.trim()
    }),"primary"));
    return box;
  }
  function discoveryEditor(o,seed,save){
    const box=el("div","","questbook");
    if(!o.copies.length){
      box.append(el("p","Place a non-consumable object under Items before attaching a discovery."));
      return box;
    }
    const item=el("select"),kind=el("select"),body=el("div","","questbook");
    for(const c of o.copies)item.append(new Option(c.name,c.id));
    if(o.copies.some(c=>c.id===seed?.item))item.value=seed.item;
    for(const [text,input] of [["Specific object",item],["Discovery action",kind]]){
      const label=el("label",text);label.append(input);box.append(label);
    }
    box.append(el("small","The character has to perform this action. Each linked object counts as an independent source. Select all links to keep, or clear both lists to detach everything for this action."),body);
    function options(){
      const writable=o.copies.find(c=>c.id===item.value).writable;
      kind.replaceChildren();
      if(writable)kind.append(new Option("Read","read"));
      kind.append(new Option("Examine","examine"));
      if(item.value===seed?.item&&(writable||seed.kind==="examine"))kind.value=seed.kind;
      render();
    }
    function render(){
      const link=o.discoveries.find(d=>d.item===item.value&&d.kind===kind.value);
      body.replaceChildren();
      function pick(title,rows,selected,tip){
        const boxes=checklist(body,title,rows,tip);
        boxes.forEach(b=>b.checked=selected.includes(b.value));
        if(rows.length>8){
          const filter=el("input");
          filter.type="search";filter.placeholder="Search "+title.toLowerCase();
          filter.setAttribute("aria-label",filter.placeholder);
          const list=boxes[0].parentNode.parentNode;
          list.before(filter);
          filter.oninput=()=>boxes.forEach((b,i)=>b.parentNode.hidden=!rows[i].name.toLowerCase().includes(filter.value.trim().toLowerCase()));
        }
        return boxes;
      }
      const facts=pick("Knowledge",o.facts.filter(f=>!f.archived||link?.facts.includes(f.id))
        .map(f=>option(f.id,(f.archived?"Archived · ":"")+info(f))),link?.facts||[],"Reading or examining reveals these active accounts.");
      const jobs=pick("Quest offers",o.commissions.filter(c=>c.giver==="discovery").map(c=>option(c.id,title(c))),
        link?.commissions||[],"Choose Discovery as the giver when creating a commission. Eligibility and deadlines still apply.");
      body.append(button("Save discovery links",()=>save({item:item.value,kind:kind.value,
        facts:checked(facts),commissions:checked(jobs)}),"primary"));
    }
    item.onchange=options;kind.onchange=render;options();
    return box;
  }
  function mount(root,journal,create,manage){
    const tabs={overview:"Quest Overview",journal:"Journal",commissions:"Commissions",knowledge:"Knowledge",provenance:"Provenance"};
    const deepLink=location.hash.split("/")[1];
    let section=Object.hasOwn(tabs,deepLink)?deepLink:"journal";
    let filters={},focusId="",data,a,signature="",limit=30;
    const bar=el("div","","invest-tabs"),panel=el("div","","stack");
    let overview;
    const add=button("+ New commission",create,"primary");
    const buttons=Object.entries(tabs).map(([key,label])=>button(label,()=>go(key)));
    const actions=el("div","","invest-tabs");
    actions.append(add,button("+ New knowledge",()=>manage("knowledge")),button("Object discoveries",()=>manage("discoveries")));
    bar.append(...buttons);root.append(bar,actions,panel);
    const itemName=id=>data.quest_options.items.find(i=>i.id===id)?.name||"Former object";
    function name(id){
      if(!id)return "Unknown";
      if(id==="admin")return "Administrator";
      if(id==="discovery")return "Discovery";
      if(id.startsWith("item:"))return itemName(id.slice(5));
      if(id.startsWith("place:"))return data.quest_options.places.find(p=>p.id===id.slice(6))?.name||"Former location";
      return data.quest_options.people.find(p=>p.id===id)?.name||"Former resident";
    }
    function linkedObjects(card,field,id){
      const links=(data.world.discoveries||[]).filter(d=>d[field].includes(id));
      if(!links.length)return;
      card.append(el("strong","Object discoveries"));
      for(const d of links){
        const label=(d.kind==="read"?"Read ":"Examine ")+itemName(d.item);
        card.append(actions.hidden?el("span",label):button(label,()=>manage("discoveries",d)));
      }
    }
    const fact=id=>a.facts.find(f=>f.id===id);
    const who=(id,stance="")=>button([name(id),stance].filter(Boolean).join(" · "),()=>go("knowledge",{actor:id}));
    function go(key,values={},id=""){
      section=key;filters=values;focusId=id;limit=30;
      history.replaceState(null,"",location.pathname+location.search+"#quests"+(key==="journal"?"":"/"+key));
      draw();root.scrollIntoView({block:"start"});
    }
    function graph(left,center,right){
      const graph=el("div","","invest-graph");
      for(const [label,nodes] of [left,center,right]){
        const col=el("div","","invest-col");
        col.append(el("strong",label),...(nodes.length?nodes:[el("small","None")]));
        graph.append(col);
      }
      return graph;
    }
    const jump=c=>button(c.title+" · "+c.status,()=>go("commissions",{},c.id));
    const inspect=f=>button(f.topic,()=>go("knowledge",{},f.id));
    function commission(c){
      const card=el("article","","card stack");
      const {incoming,outgoing}=neighbors(a.commissions,c);
      const person=name(c.giver);
      card.append(el("small",c.chain||"Independent commission"),el("h2",c.title+(c.cross_city?" · Cross-city":"")),
        el("p",person+" · "+policies[c.policy]+" · Up to "+c.limit+(c.required?" · Required duty":"")),
        el("small","Hours "+c.starts+"–"+c.expires+" · "+c.issued.length+" issued · "+c.status),
        graph(["Requires",incoming.map(jump)],["Selected",[el("b",c.title)]],["Unlocks",outgoing.map(jump)]));
      linkedObjects(card,"commissions",c.id);
      for(const note of c.blockers)card.append(el("p",note,"quest-warning"));
      const eligible=c.eligible.length?c.eligible.map(name).join(", "):({any:"Any character",npc:"NPCs",player:"Players"}[c.audience]||"Any character");
      card.append(el("p","Eligible · "+eligible));
      if(c.qualification&&fact(c.qualification)){
        const line=el("div","","inline");
        line.append(el("strong","Must know"),inspect(fact(c.qualification)));card.append(line);
      }
      const list=el("ol"),opts={...data.quest_options,...a};
      for(const s of c.steps){
        const li=el("li",QuestBook.stepLabel(s,opts));
        if(s.fact&&fact(s.fact))li.append(" ",button("Inspect clue",()=>go("knowledge",{},s.fact)));
        if(s.commission){
          const ref=a.commissions.find(x=>x.id===s.commission);
          if(ref)li.append(" ",jump(ref));
        }
        list.append(li);
      }
      card.append(list);
      if(c.reward){
        const r=c.reward,via=r.via==="system"?"System":r.via.startsWith("person:")?name(r.via.slice(7)):
          opts.places.find(p=>p.id===r.via.slice(6))?.name||"Former location";
        card.append(el("p","Reward · "+r.quantity+" × "+(r.name||opts.reward_types.find(t=>t.id===r.type)?.name||"Unknown item")+" · "+via));
      }
      for(const q of data.quests.filter(q=>c.issued.includes(q.id))){
        card.append(el("small",name(q.assignee)+" · "+QuestBook.statusLabel(q)+" · "+q.index+"/"+q.steps.length+" steps"));
      }
      return card;
    }
    function knowledge(f){
      const card=el("article","","card stack");
      const holders=f.holders.map(id=>who(id,a.beliefs[id]?.[f.id]||"undecided"));
      card.append(el("h2",f.topic),el("small",(f.archived?"Archived · ":"")+"Importance · "+(f.importance||"normal")),el("p",f.text),
        graph(["Original sources",f.sources.map(id=>who(id))],["Claim",[el("b",f.topic)]],["Known by",holders]),
        button("Trace this claim",()=>go("provenance",{fact:f.id})));
      if(!actions.hidden){
        const tools=el("div","","inline");
        tools.append(button("Edit knowledge",()=>manage("knowledge",f)),button(f.archived?"Restore":"Archive",()=>manage("archive",f)));
        card.append(tools);
      }
      linkedObjects(card,"facts",f.id);
      if(f.conflict){
        card.append(el("strong","Conflicting accounts","quest-warning"));
        for(const other of a.facts.filter(g=>g.id!==f.id&&g.conflict===f.conflict)){
          card.append(button(info(other),()=>go("knowledge",{},other.id)));
        }
      }
      const linked=a.commissions.filter(c=>c.qualification===f.id||c.steps.some(s=>s.fact===f.id));
      if(linked.length)card.append(el("strong","Related commissions"),...linked.map(jump));
      return card;
    }
    function eventRow(e){
      const row=el("article","","card stack");
      const time=new Date(e.time).toLocaleString(undefined,{timeZone:data.world.timezone});
      row.append(el("small",time+" · "+e.kind),el("strong",[e.actor,e.target,e.other].filter(Boolean).map(name).join(" → ")));
      if(e.item)row.append(el("small","Object · "+itemName(e.item)));
      if(e.fact&&fact(e.fact))row.append(button(info(fact(e.fact)),()=>go("knowledge",{},e.fact)));
      if(e.origins?.length)row.append(el("small","Original sources · "+e.origins.map(name).join(", ")));
      return row;
    }
    function draw(){
      Object.keys(tabs).forEach((key,i)=>buttons[i].setAttribute("aria-pressed",key===section));
      journal.hidden=section!=="journal";panel.hidden=!journal.hidden;
      overview=null;
      panel.replaceChildren();
      if(section==="overview"){
        overview=QuestOverview.mount(panel,id=>go("commissions",{},id));
        overview(data);
        return;
      }
      if(!journal.hidden)return;
      const fields=el("div","","invest-fields"),results=el("div","","stack");
      function field(key,label,choices){
        const wrap=el("label",label),control=el(choices?"select":"input");
        if(choices)for(const {id,name} of choices)control.append(new Option(name,id));
        else control.type="search";
        control.value=filters[key]||"";
        control.oninput=()=>{filters[key]=control.value;focusId="";limit=30;list()};
        wrap.append(control);fields.append(wrap);return control;
      }
      field("actor","Character",[option("","All characters"),...data.quest_options.people]);
      if(section==="commissions"){
        const mystery=el("div","","inline");
        for(const m of a.mysteries||[]){
          const detail=el("details");
          detail.append(el("summary",m.title),el("p",m.description));
          for(const chain of m.chains)detail.append(button(chain,()=>go("commissions",{chain})));
          mystery.append(detail);
        }
        if(mystery.childElementCount)panel.append(mystery);
        field("travel","Travel",[option("","All routes"),option("cross","Cross-city only")]);
        field("chain","Quest chain",[option("","All chains"),...Array.from(new Set(a.commissions.map(c=>c.chain).filter(Boolean)),v=>option(v,v))]);
        field("scope","Status",[option("","All commissions"),option("unissued","Never issued"),option("blockers","With blockers"),
          ...Array.from(new Set(a.commissions.map(c=>c.status)),v=>option(v,v))]);
        field("query","Find commission");
      }else if(section==="knowledge"){
        field("scope","Knowledge",[option("","All information"),option("active","Active"),option("archived","Archived"),option("conflicts","Conflicting reports"),
          option("source","Original source"),option("believe","Believed"),option("doubt","Doubted"),option("undecided","Undecided")]);
        field("query","Search claims");
      }else{
        field("kind","Event",[option("","All events"),...Array.from(new Set(a.events.map(e=>e.kind)),v=>option(v,v))]);
        field("fact","Information",[option("","All information"),...a.facts.map(f=>option(f.id,info(f)))]);
      }
      const header=el("div","","row"),count=el("small");
      header.append(count,button("Clear filters",()=>go(section)));
      panel.append(fields,header,results);
      function list(){
        const rows=matching(section,a,filters);
        results.replaceChildren();
        count.textContent=rows.length+" results · World hour "+a.hours;
        if(!rows.length){
          results.append(el("p",section==="provenance"?"No recorded events match these filters.":"No results match these filters.","card"));return;
        }
        if(section==="provenance"){
          results.append(...rows.slice(0,limit).map(eventRow));
          if(rows.length>limit)results.append(button("Show older events",()=>{limit+=30;list()}));
          return;
        }
        const commissions=section==="commissions";
        const selected=rows.find(x=>x.id===focusId)||rows[0];
        focusId=selected.id;
        const chooser=el("label",commissions?"Inspect commission":"Inspect claim"),control=el("select");
        for(const x of rows)control.append(new Option(commissions?x.title+" · "+x.status:info(x),x.id));
        control.value=focusId;control.onchange=()=>{focusId=control.value;list();results.querySelector("select").focus({preventScroll:true})};
        chooser.append(control);
        results.append(chooser,commissions?commission(selected):knowledge(selected));
      }
      list();
    }
    return (next,writable,selectedFact)=>{
      data=next;a=data.phase18;
      root.hidden=!a;
      if(!a){journal.hidden=false;return}
      actions.hidden=!writable;
      if(selectedFact){signature="";go("knowledge",{},selectedFact);return}
      if(section==="overview"&&overview){overview(data);return}
      const fresh=JSON.stringify([section,a,writable,data.world.discoveries,data.quest_options.people,data.quests.map(q=>[q.id,q.status,q.index])]);
      if(signature===fresh||panel.contains(document.activeElement)||panel.querySelector("details[open]"))return;
      signature=fresh;draw();
    };
  }
  return {mount,matching,neighbors,controls,claimEditor,discoveryEditor};
})();
