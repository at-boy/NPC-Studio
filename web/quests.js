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
    const topic=s.topic||o.facts?.find(f=>f.id===s.fact)?.topic||"the requested information";
    const copy=o.items.find(i=>i.id===s.item)?.name||"the object";
    switch(s.kind){
      case "read":return "Read "+copy;
      case "locate":return "Locate "+copy;
      case "examine":return "Examine "+copy;
      case "document":return "Record "+topic+" in "+copy;
      case "deliver_document":return "Deliver "+copy+" to "+who;
      case "publish":return "Publish "+topic+" in "+copy+" at "+name(o.places,s.target);
      case "investigate":return "Investigate "+topic;
      case "confirm":return "Confirm "+topic+" independently";
      case "learn":return "Learn about "+topic;
      case "report":return "Report to "+who+" about "+topic;
      case "inform":return "Inform "+who+" about "+topic;
      case "introduce":return "Introduce "+who+" to "+name(o.people,s.other);
      case "recruit":return "Recruit for "+(s.topic||o.commissions?.find(c=>c.id===s.commission)?.title||"the commission");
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
    return {active:"Accepted",offered:"Offered",declined:"Declined",abandoned:"Abandoned",completed:"Resolved",cancelled:"Cancelled"}[q.status]||"Unknown";
  }
  function canReoffer(q,people){
    return q.status==="offered"&&q.issuer==="admin"&&people.some(p=>p.id===q.assignee&&p.kind==="npc"&&!p.support_only);
  }
  function rewardLabel(r){
    return r?r.quantity+" × "+r.name+" · "+r.source:"No reward";
  }
  function rewardEditor(parent,o,initial,personal=false){
    const group=node("fieldset","","quest-recipients");
    group.append(node("legend","Reward per recipient"));
    const type=node("select"),qty=node("input"),via=node("select");
    type.append(new Option("No reward",""));
    for(const t of o.reward_types)type.append(new Option(t.name+(personal?" · "+t.count+" available":""),t.id));
    qty.type="number";qty.min=1;qty.max=1000;qty.value=initial?.quantity??1;
    via.append(new Option("System · deliver directly","system"));
    for(const l of o.places)via.append(new Option("Collect at "+l.name,"place:"+l.id));
    for(const n of o.keepers)via.append(new Option("Hand over by "+n.name,"person:"+n.id));
    for(const [text,input] of [["Item type",type],["Quantity",qty],["Delivery",via]]){
      const label=node("label",text);label.append(input);group.append(label);
    }
    const note=node("small");
    group.append(note);parent.append(group);
    if(initial){type.value=initial.type;via.value=initial.via}
    function update(){
      qty.parentNode.hidden=!type.value;
      via.parentNode.hidden=personal||!type.value;
      if(personal){
        qty.max=Math.min(1000,o.reward_types.find(t=>t.id===type.value)?.count||1);
        note.textContent="Your items are reserved now. Meet the recipient and hand them over in My quests after completion. Declining or abandoning returns them.";
        return;
      }
      note.textContent=!type.value?"Rewards use portable, non-unique item types.":
        via.value==="system"?"Created in the recipient’s inventory.":
        via.value.startsWith("place:")?"Reserved for collection here through My quests.":
        "Reserved in this NPC’s inventory until they choose to hand it over.";
    }
    type.onchange=via.onchange=update;update();
    return ()=>type.value?{type:type.value,quantity:Number(qty.value),...(personal?{}:{via:via.value})}:null;
  }
  function resolution(o,q,action,submit){
    const box=node("div","","questbook");
    box.append(node("h3",q.title),node("p",name(o.people,q.assignee)+" · "+q.index+" / "+q.steps.length+" steps verified"));
    const editing=action==="reward",payment=node("select");
    if(!editing){
      payment.append(new Option("Give no reward","none"));
      if(q.reward&&!q.reward.released)payment.append(new Option("Give original · "+rewardLabel(q.reward),"original"));
      payment.append(new Option("Give another reward","replacement"));
      payment.value=action==="complete"&&q.reward&&!q.reward.released?"original":"none";
      const label=node("label","Payment");label.append(payment);box.append(label);
    }
    const area=node("div");box.append(area);
    if(editing&&q.reward?.personal)box.append(node("p","Saving returns the pledged items to the giver."));
    const read=rewardEditor(area,o,editing&&!q.reward?.personal?q.reward:null);
    payment.onchange=()=>area.hidden=!editing&&payment.value!=="replacement";
    payment.onchange();
    const save=button(editing?"Save reward":action==="complete"?"Confirm completion":"Confirm cancellation",()=>{
      submit({id:q.id,expected:q.status,history_length:q.history.length,action,
              payment:payment.value,reward:area.hidden?null:read()});
    });
    save.className="primary";
    if(!editing)box.append(node("p","This closes the quest permanently and preserves its step history."));
    box.append(save);return box;
  }
  function journal(data,respond,reuse,reoffer,resolve){
    const root=node("div","","questbook");
    if(!data.quests.length)root.append(node("p","No quests yet. Offer the first one."));
    for(const q of [...data.quests].reverse()){
      const refs=Object.entries(q.names||{}).map(([id,name])=>({id,name}));
      const o={...data.quest_options,...data.phase18,people:[...data.quest_options.people,...refs],items:[...data.quest_options.items,...refs]};
      const card=node("article","","card");
      const header=node("div","","quest-header");
      header.append(node("small",(q.issuer==="discovery"?"Discovery":q.issuer==="admin"?"Administrator":name(o.people,q.issuer))+" → "+name(o.people,q.assignee)),
        node("strong",statusLabel(q),"quest-badge quest-"+q.status));
      card.append(header,node("h3",q.title),node("small",q.index+" / "+q.steps.length+" steps complete"));
      if(q.parent)card.append(node("p","Delegated step · No share of the original reward"));
      if(q.policy==="cooperative")card.append(node("p","Cooperative quest · Shared progress"));
      if(q.chain)card.append(node("small","Quest chain · "+q.chain));
      if(q.reward){
        const heading=q.reward.released?"Returned to giver":q.reward.personal&&!q.payout?"Reserved with giver":"Planned reward";
        card.append(node("p",heading+" · "+rewardLabel(q.reward)));
      }
      if(q.override)card.append(node("p","Administrator "+(q.status==="completed"?"marked done":"cancelled")+(q.payout?"":" · No reward given")));
      if(q.payout){
        const r=q.payout;
        const state=r.state==="delivered"?"Delivered":r.via.startsWith("place:")?"Awaiting collection":"Awaiting handoff";
        card.append(node("p",state+" · "+rewardLabel(r),"quest-next"));
      }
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
      if(resolve&&["active","offered","abandoned","declined"].includes(q.status)){
        if(["active","offered"].includes(q.status))card.append(button("Edit reward",()=>resolve(q,"reward")));
        card.append(button("Mark done",()=>resolve(q,"complete")),button("Cancel quest",()=>resolve(q,"cancel")));
      }
      if(respond&&q.can_handoff)card.append(button("Hand over reward",()=>respond(q.id,"handoff")));
      if(respond&&q.assignee===data.user.id){
        if(q.status==="active"&&!q.parent&&q.can_delegate===true&&q.index<q.steps.length){
          const step=q.steps[q.index];
          const targets=data.quest_options.people.filter(p=>!p.support_only&&![data.user.id,step.target,step.other].includes(p.id));
          if(targets.length){
            const details=node("details"),select=node("select"),label=node("label","Ask someone nearby");
            for(const p of targets)select.append(new Option(p.name,p.id));
            label.append(select);
            details.append(node("summary","Delegate current step · Unpaid"),label,
              button("Offer step",()=>respond(q.id,"delegate",{target:select.value,index:q.index})));
            card.append(details);
          }else card.append(node("small","Meet another eligible helper to delegate this step."));
        }
        if(q.can_claim)card.append(button("Collect reward",()=>respond(q.id,"claim")));
        for(const a of q.status==="offered"?["Accept","Decline"]:q.status==="active"?["Abandon"]:[])
          card.append(button(a,()=>respond(q.id,a.toLowerCase())));
      }
      root.append(card);
    }
    return root;
  }
  function editor(o,admin,submit,sourceQuest,commission=false){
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
    const eligible=o.people.filter(p=>!p.support_only);
    let recipients;
    if(commission){
      recipients=Investigation.controls(box,o,field);
    }else if(admin){
      const group=node("fieldset","","quest-recipients");
      group.append(node("legend","Assign to one or more characters"),
        node("small","NPCs start immediately. Players choose whether to accept. Each recipient has separate progress."));
      const list=node("div","","quest-people");
      const boxes=eligible.map(p=>{
        const wrap=node("label"),box=node("input");
        box.type="checkbox";box.value=p.id;
        wrap.append(box,node("span",p.name+" · "+(p.kind==="npc"?"NPC":"Player")));
        list.append(wrap);return box;
      });
      group.append(list);
      box.append(group);
      recipients=()=>({assignees:boxes.filter(b=>b.checked).map(b=>b.value)});
    }else{
      const assignee=field(box,"Offer to",eligible);
      if(eligible.length>1)assignee.value=eligible[1].id;
      recipients=()=>({assignee:assignee.value});
    }
    function append(initial={}){
      if(steps.children.length>=24)return;
      const row=node("section","","card"),args=node("div");
      const kinds=["meet","visit","obtain","deliver","message"];
      const facts=o.facts?.filter(f=>!f.archived||f.id===initial.fact);
      const copies=o.copies||[];
      const documents=copies.filter(i=>i.writable);
      if(admin&&facts){
        kinds.push("introduce");
        if(facts.length)kinds.push("learn","investigate","confirm","inform","report");
        if(copies.length)kinds.push("locate","examine");
        if(documents.length){
          kinds.push("read","deliver_document");
          if(facts.length)kinds.push("document","publish");
        }
        if(o.commissions?.length)kinds.push("recruit");
      }
      const kind=field(row,"Step",kinds.map(id=>({id,name:id[0].toUpperCase()+id.slice(1).replace("_"," ")})));
      row.append(args,button("Remove step",()=>row.remove()));steps.append(row);
      if(initial.kind){
        if(!kinds.includes(initial.kind))kind.append(new Option(initial.kind+" · unavailable",initial.kind));
        kind.value=initial.kind;
      }
      kind.onchange=()=>{
        args.replaceChildren();
        const k=kind.value,read={};
        if(k==="deliver"||k==="obtain"){
          read.item=reference(args,"Item type or specific copy",o.items,initial.item);
          const n=field(args,"Quantity");n.type="number";n.min=1;n.value=initial.quantity??1;read.quantity=()=>Number(n.value);
        }
        if(["read","locate","examine","document","deliver_document","publish"].includes(k)){
          const any=["locate","examine"].includes(k);
          const choices=any?copies:documents.filter(i=>k==="deliver_document"?i.transferable!==false:k!=="publish"||i.visible!==false);
          const copy=field(args,any?"Specific object":"Specific document",choices);
          if(!choices.length)args.append(node("small",k==="publish"?"Place a visible document first.":"Place a portable, tradeable document first."));
          if(initial.item)copy.value=initial.item;
          read.item=()=>copy.value;
          if(k==="publish")args.append(node("small","Make the document publicly accessible at this location with the selected information recorded."));
          if(k==="document")args.append(node("small","The character must know the information and record it using the document action."));
        }
        if(["learn","investigate","confirm","inform","report","document","publish"].includes(k)){
          const fact=field(args,"Information",facts.map(f=>({id:f.id,name:f.topic+" · "+f.text})));
          if(initial.fact)fact.value=initial.fact;
          read.fact=()=>fact.value;
        }
        if(k==="recruit"){
          const c=field(args,"Commission",o.commissions.map(c=>({id:c.id,name:c.title})));
          if(initial.commission)c.value=initial.commission;
          read.commission=()=>c.value;
        }
        if(k==="introduce")read.other=reference(args,"Introduce to",o.people,initial.other);
        if(["meet","deliver","visit","message","introduce","inform","report","deliver_document","publish"].includes(k)){
          const places=o.places.map(x=>({id:"place:"+x.id,name:"Place · "+x.name}));
          const location=k==="visit"||k==="publish";
          read.target=reference(args,location?"Location":"Recipient or destination",
            location?o.places:k==="deliver"?[...o.people,...places]:o.people,initial.target);
        }
        if(k==="message"){
          const msg=field(args,"Exact words to deliver");msg.maxLength=500;msg.value=initial.message||"";read.message=()=>msg.value.trim();
        }
        row.valueOfStep=()=>({kind:k,...Object.fromEntries(Object.entries(read).map(([key,f])=>[key,f()]))});
      };
      kind.onchange();
      initial={};
    }
    const reward=o.reward_types&&(admin||o.reward_types.length)?rewardEditor(box,o,sourceQuest?.reward?.personal?null:sourceQuest?.reward,!admin):null;
    const save=button(commission?"Create commission":admin?"Create quest":"Offer quest",()=>submit({
      title:title.value.trim(),...(reward?{reward:reward()}:{}),...recipients(),steps:[...steps.children].map(r=>r.valueOfStep())}));
    if(admin)save.className="primary";
    box.append(steps,button("+ Add step",()=>append()),save);
    if(sourceQuest)sourceQuest.steps.forEach(append);
    else append();
    return box;
  }
  return {journal,editor,resolution,stepLabel,statusLabel,canReoffer};
})();
