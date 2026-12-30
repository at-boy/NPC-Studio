"use strict";
const QuestBook=(()=>{
  function node(tag,text="",cls=""){
    const e=document.createElement(tag);e.className=cls;e.textContent=text;return e;
  }
  function button(label,fn){
    const b=node("button",label);b.type="button";b.onclick=fn;return b;
  }
  function name(list,id){return list.find(x=>x.id===id)?.name??id}
  function stepLabel(s,o){
    const who=name(o.people,s.target);
    const item=(s.quantity||1)+" × "+name(o.items,s.item);
    switch(s.kind){
      case "obtain":return "Obtain "+item;
      case "meet":return "Meet "+who;
      case "visit":return "Visit "+name(o.places,s.target);
      case "message":return "Tell "+who+" “"+s.message+"”";
      case "deliver":return "Deliver "+item+" to "+(s.target.startsWith("place:")?
        name(o.places,s.target.slice(6)):who)+(s.delivered?" · "+s.delivered+" delivered":"");
    }
  }
  function statusLabel(q){
    if(q.status==="active"&&q.assigned)return "Assigned";
    return {active:"Accepted",offered:"Offered",declined:"Declined",abandoned:"Abandoned",completed:"Resolved"}[q.status]||"Unknown";
  }
  function canReoffer(q,people){
    return q.status==="offered"&&q.issuer==="admin"&&people.some(p=>p.id===q.assignee&&p.kind==="npc");
  }
  function journal(data,respond,reuse,reoffer){
    const root=node("div","","questbook");
    if(!data.quests.length)root.append(node("p","No quests yet. Offer the first one."));
    for(const q of [...data.quests].reverse()){
      const refs=Object.entries(q.names||{}).map(([id,name])=>({id,name}));
      const o={...data.quest_options,people:[...data.quest_options.people,...refs],items:[...data.quest_options.items,...refs]};
      const card=node("article","","card");
      const header=node("div","","quest-header");
      header.append(node("small",(q.issuer==="admin"?"Administrator":name(o.people,q.issuer))+" → "+name(o.people,q.assignee)),
        node("strong",statusLabel(q),"quest-badge quest-"+q.status));
      card.append(header,node("h3",q.title),node("small",q.index+" / "+q.steps.length+" steps complete"));
      for(const alert of q.alerts||[])card.append(node("p","⚠ "+alert,"quest-warning"));
      const list=node("ol");
      q.steps.forEach((s,i)=>{
        const li=node("li",(i<q.index?"✓ ":i===q.index&&q.status==="active"?"Next · ":"")+stepLabel(s,o));
        if(i===q.index&&q.status==="active")li.className="quest-next";
        list.append(li);
      });
      const history=node("details");
      history.append(node("summary","History · "+q.history.length));
      for(const h of q.history)history.append(node("p",new Date(h.time).toLocaleString(undefined,
        {timeZone:data.world.timezone})+" · "+h.text));
      card.append(list,history);
      if(reoffer&&canReoffer(q,o.people))card.append(button("Reoffer",()=>reoffer(q)));
      if(reuse)card.append(button("Reuse quest",()=>reuse(q)));
      if(respond&&q.assignee===data.user.id){
        for(const a of q.status==="offered"?["Accept","Decline"]:q.status==="active"?["Abandon"]:[])
          card.append(button(a,()=>respond(q.id,a.toLowerCase())));
      }
      root.append(card);
    }
    return root;
  }
  function editor(o,admin,submit,sourceQuest){
    const box=node("div","","questbook"),steps=node("div");
    function field(parent,label,choices){
      const wrap=node("label",label),el=node(choices?"select":"input");
      if(choices)for(const x of choices)el.append(new Option(x.name,x.id));
      wrap.append(el);parent.append(wrap);return el;
    }
    function reference(parent,label,choices,value){
      const select=field(parent,label,choices);
      if(!admin)return ()=>select.value;
      select.append(new Option("Enter a missing reference…","@missing"));
      const custom=field(parent,"Missing name or ID");
      if(value!==undefined){
        if(choices.some(x=>x.id===value))select.value=value;
        else{select.value="@missing";custom.value=value}
      }
      select.onchange=()=>custom.parentNode.hidden=select.value!=="@missing";
      select.onchange();
      return ()=>select.value==="@missing"?custom.value.trim():select.value;
    }
    const title=field(box,"Quest title");
    title.maxLength=160;
    if(sourceQuest)title.value=sourceQuest.title;
    let recipients;
    if(admin){
      const group=node("fieldset","","quest-recipients");
      group.append(node("legend","Assign to one or more characters"),
        node("small","NPCs start immediately. Players choose whether to accept. Each recipient has separate progress."));
      const list=node("div","","quest-people");
      const boxes=o.people.map(p=>{
        const wrap=node("label"),box=node("input");
        box.type="checkbox";box.value=p.id;
        wrap.append(box,node("span",p.name+" · "+(p.kind==="npc"?"NPC":"Player")));
        list.append(wrap);return box;
      });
      group.append(list);
      box.append(group);
      recipients=()=>({assignees:boxes.filter(b=>b.checked).map(b=>b.value)});
    }else{
      const assignee=field(box,"Offer to",o.people);
      recipients=()=>({assignee:assignee.value});
    }
    function append(initial={}){
      if(steps.children.length>=24)return;
      const row=node("section","","card"),args=node("div");
      const kind=field(row,"Step",["meet","visit","obtain","deliver","message"].map(id=>({id,name:id[0].toUpperCase()+id.slice(1)})));
      row.append(args,button("Remove step",()=>row.remove()));steps.append(row);
      if(initial.kind)kind.value=initial.kind;
      kind.onchange=()=>{
        args.replaceChildren();
        const k=kind.value,read={};
        if(k==="deliver"||k==="obtain"){
          read.item=reference(args,"Item type or specific copy",o.items,initial.item);
          const n=field(args,"Quantity");n.type="number";n.min=1;n.value=initial.quantity??1;read.quantity=()=>Number(n.value);
        }
        if(k!=="obtain"){
          const places=o.places.map(x=>({id:"place:"+x.id,name:"Place · "+x.name}));
          read.target=reference(args,k==="visit"?"Location":"Recipient or destination",
            k==="visit"?o.places:k==="deliver"?[...o.people,...places]:o.people,initial.target);
        }
        if(k==="message"){
          const msg=field(args,"Exact words to deliver");msg.maxLength=500;msg.value=initial.message||"";read.message=()=>msg.value.trim();
        }
        row.valueOfStep=()=>({kind:k,...Object.fromEntries(Object.entries(read).map(([key,f])=>[key,f()]))});
      };
      kind.onchange();
      initial={};
    }
    const save=button(admin?"Create quest":"Offer quest",()=>submit({
      title:title.value.trim(),...recipients(),steps:[...steps.children].map(r=>r.valueOfStep())}));
    if(admin)save.className="primary";
    box.append(steps,button("+ Add step",()=>append()),save);
    if(sourceQuest)sourceQuest.steps.forEach(append);
    else append();
    return box;
  }
  return {journal,editor,stepLabel,statusLabel,canReoffer};
})();
