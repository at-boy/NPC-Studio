"use strict";
// Read-only projection of the admin snapshot. The server owns eligibility and commission status.
const QuestData=(()=>{
  function build(data){
    const options={people:[],places:[],items:[],commissions:[],facts:[],...data.quest_options,...data.phase18};
    const book=new Map(options.commissions.map(c=>[c.id,c]));
    const names=new Map(options.people.map(p=>[p.id,p.name]));
    const person=id=>names.get(id)||"Former character";
    const giver=id=>id==="admin"?"Administrator":id==="discovery"?"Object discovery":person(id);
    const issued=new Map(),direct=new Map(),nodes=[];
    for(const q of data.quests||[]){
      // A commission with several recipients still counts once. Keep orphan records visible.
      const linked=book.has(q.commission);
      const groups=linked?issued:direct;
      const key=linked?q.commission:q.batch?"batch:"+q.batch:"quest:"+q.id;
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(q);
    }

    function node(spec,records,source){
      const combined=[...(spec.eligible||[]),...records.map(q=>q.assignee)].filter(Boolean);
      const blockers=[...(spec.blockers||[]),...records.flatMap(q=>q.alerts||[])];
      const steps=(spec.steps||[]).map(step=>{
        // Delivered quantities belong to each recipient, not the whole batch.
        const s=source==="Direct"&&records.length>1?{...step,delivered:0}:step;
        return QuestBook.stepLabel(s,options)||s.kind;
      });
      return {
        giverId:spec.giver??spec.issuer,title:spec.title,status:spec.status,source,chain:spec.chain||"",crossCity:!!spec.cross_city,
        starts:spec.starts??null,expires:spec.expires??null,requires:[],unlocks:[],records,steps,
        people:[...new Set(combined)].map(person),conditions:[],blockers:[...new Set(blockers)]
      };
    }

    for(const records of direct.values()){
      const q=records[0],n=node(q,records,"Direct");
      n.id="q:"+q.id;
      n.giver=giver(q.issuer);
      // A batch has no shared server status. Preserve each outcome in records.
      if(records.some(r=>r.status!==q.status))n.status="mixed";
      n.conditions.push("Recipients · "+n.people.join(", "));
      if(q.parent)n.conditions.push("Delegated step · "+((q.parent_index??0)+1));
      if(q.commission)n.blockers.push("Missing original commission");
      nodes.push(n);
    }

    const commissions=new Map();
    for(const c of book.values()){
      const source=c.giver==="admin"?"Administrator":c.giver==="discovery"?"Discovery":"NPC";
      const n=node(c,issued.get(c.id)||[],source);
      n.id="c:"+c.id;
      n.giver=giver(c.giver);
      const add=text=>n.conditions.push(text);
      const audience={npc:"NPCs only",player:"Players only"}[c.audience]||"Any character";
      add("Eligible · "+(c.eligible?.length?c.eligible.map(person).join(", "):audience));
      if(c.qualification)add("Must know · "+(options.facts.find(f=>f.id===c.qualification)?.topic||"Missing knowledge"));
      if(c.policy==="first")add("First to accept");
      if(c.policy==="individual")add("Independent assignments · Up to "+c.limit);
      if(c.policy==="cooperative")add("Shared progress · All "+c.limit+" must accept");
      if(source==="NPC")add((c.required?"Required duty":"Optional offer")+" · Meet the recipient and offer privately");
      if(source==="Administrator")add("Automatic issue below three active or offered quests per recipient");
      if(source==="Discovery"){
        const triggers=(data.world?.discoveries||[]).filter(d=>d.commissions.includes(c.id)).map(d=>
          (d.kind==="read"?"Read ":"Examine ")+(options.items.find(i=>i.id===d.item)?.name||"Missing object"));
        if(triggers.length)add("Discover · "+triggers.join(" or "));
      }
      for(const id of new Set(c.requires||[])){
        const prerequisite=book.get(id);
        if(!prerequisite){n.blockers.push("Missing prerequisite · "+id);continue}
        n.requires.push("c:"+id);
        add("Requires · "+prerequisite.title+" · "+prerequisite.status);
      }
      commissions.set(n.id,n);
      nodes.push(n);
    }
    for(const n of commissions.values()){
      for(const id of n.requires)commissions.get(id).unlocks.push(n.id);
    }
    return nodes;
  }
  return {build};
})();
