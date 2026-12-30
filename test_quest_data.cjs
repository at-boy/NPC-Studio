const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm"),fs=require("node:fs");
const code=name=>fs.readFileSync(__dirname+"/web/"+name+".js","utf8");
const {build}=vm.runInNewContext(code("quests")+"\n"+code("quest-data")+"\nQuestData");

function state(){
  return {
    quest_options:{
      people:[{id:"a",name:"Ada"},{id:"b",name:"Bram"}],
      places:[{id:"work",name:"Workshop"}],items:[{id:"book",name:"Logbook"}]
    },
    world:{discoveries:[{item:"book",kind:"read",commissions:["find"]}]},
    phase18:{
      facts:[{id:"seal",topic:"Who signed the seal"}],
      commissions:[
        {id:"find",title:"Find the marks",giver:"discovery",status:"active",eligible:[],
          requires:[],issued:["j"],blockers:[],policy:"first",limit:1,starts:0,expires:12,steps:[{kind:"read",item:"book"}]},
        {id:"give",title:"Tell Ada",giver:"b",chain:"Bell",status:"scheduled",eligible:["a"],
          requires:["find"],issued:[],qualification:"seal",blockers:["Opens at hour 6"],required:true,
          starts:6,expires:24,policy:"individual",limit:1,steps:[{kind:"visit",target:"work"}]}
      ]
    },
    quests:[
      {id:"j",title:"Find the marks",commission:"find",assignee:"a",status:"active",history:[{text:"Accepted"}]},
      {id:"find",title:"Find the marks",issuer:"admin",assignee:"b",status:"completed",steps:[{kind:"meet",target:"a"}]}
    ]
  };
}

test("overview counts each design once, preserves journal history and avoids collisions",()=>{
  const data=state(),before=JSON.stringify(data);
  const rows=build(data);
  assert.equal(rows.length,3);
  const find=rows.find(n=>n.id==="c:find"), direct=rows.find(n=>n.id==="q:find");
  assert.equal(find.records[0],data.quests[0]);
  assert.equal(find.records[0].history[0].text,"Accepted");
  assert.equal(find.source,"Discovery");
  assert.match(find.conditions.join(" "),/Read Logbook/);
  assert.equal(direct.source,"Direct");
  assert.equal(direct.giver,"Administrator");
  assert.equal(direct.steps[0],"Meet Ada");
  assert.equal(direct.starts,null);
  assert.equal(JSON.stringify(data),before);
});

test("dependencies retain time gates and multiple prerequisites across chains",()=>{
  const data=state();
  data.phase18.commissions.push({id:"next",title:"Finale",giver:"admin",status:"blocked",eligible:["a"],
    requires:["find","give"],policy:"individual",limit:1,blockers:["Waiting for Tell Ada"]});
  const rows=build(data);
  const find=rows.find(n=>n.id==="c:find"), give=rows.find(n=>n.id==="c:give");
  assert.deepEqual([...find.unlocks],["c:give","c:next"]);
  assert.deepEqual([...give.requires],["c:find"]);
  assert.equal(give.giver,"Bram");
  assert.equal(give.source,"NPC");
  assert.equal(give.steps[0],"Visit Workshop");
  assert.equal(give.starts,6);
  assert.equal(give.expires,24);
  assert.equal(give.status,"scheduled");
  assert.ok(give.blockers.includes("Opens at hour 6"));
  for(const name of ["Ada","Who signed the seal","Find the marks"])assert.ok(give.conditions.join(" ").includes(name));
});

test("an available commission can have multiple records and offers without changing server status",()=>{
  const data=state();
  const c=data.phase18.commissions[0];
  Object.assign(c,{status:"available",policy:"cooperative",limit:2,issued:["j","k"]});
  data.quests.push({id:"k",commission:c.id,status:"offered",assignee:"b",alerts:["Missing item"]});
  const find=build(data).find(n=>n.id==="c:find");
  assert.equal(find.records.length,2);
  assert.equal(find.status,"available");
  assert.ok(find.blockers.includes("Missing item"));
  assert.match(find.conditions.join(" "),/2/);
});

test("a missing template or prerequisite does not hide unrelated journal entries",()=>{
  const data=state();
  data.phase18.commissions.shift();
  const rows=build(data);
  assert.equal(rows.length,3);
  assert.match(rows.find(n=>n.id==="c:give").blockers.join(" "),/missing/i);
  assert.equal(build({}).length,0);
});

test("multi-recipient assignments retain separate outcomes under the same design",()=>{
  const data=state();
  const q=data.quests[1];
  q.batch="admin-run";
  data.quests.push({...q,id:"copy",assignee:"a",status:"active"});
  const rows=build(data);
  assert.equal(rows.length,3);
  const batch=rows.find(n=>n.id==="q:find");
  assert.equal(batch.records.length,2);
  assert.equal(batch.status,"mixed");
  assert.deepEqual([...batch.people],["Bram","Ada"]);
});
