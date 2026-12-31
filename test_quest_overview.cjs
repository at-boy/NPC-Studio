const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm"),fs=require("node:fs");
const code=fs.readFileSync(__dirname+"/web/quest-overview.js","utf8");
const {matches}=vm.runInNewContext(code+"\nQuestOverview");
const node={title:"Winter log",source:"Discovery",status:"available",giver:"Object discovery",
  chain:"Crossing",people:["Elin Ward"],steps:["Read the ledger"],conditions:["Examine the bell"]};

test("a discovery can be filtered by availability and origin independently",()=>{
  assert.ok(matches(node,{status:"available",source:"Discovery",chain:"Crossing"}));
  assert.ok(!matches(node,{status:"blocked",source:"Discovery"}));
  assert.ok(!matches(node,{source:"NPC"}));
  assert.ok(!matches(node,{chain:"Other"}));
});
test("search includes recipients, requirements and objectives",()=>{
  for(const query of ["  ELIN ", "winter","bell","ledger","crossing"])assert.ok(matches(node,{query}));
  assert.ok(!matches(node,{query:"missing"}));
});

const {characterQuests}=vm.runInNewContext(code+"\nQuestOverview");
test("personal status comes from actual assignments, including player offers and shared batches",()=>{
  const batch={...node,giverId:"npc",records:[{assignee:"p",status:"offered"},{assignee:"b",status:"completed"}]};
  const unissued={...node,giverId:"npc",records:[]};
  const all=[batch,unissued];
  assert.equal(characterQuests(all,"p","received")[0].status,"offered");
  assert.equal(characterQuests(all,"b","received")[0].records.length,1);
  assert.equal(characterQuests(all,"b","received")[0].status,"completed");
  assert.equal(characterQuests(all,"Elin Ward","received").length,0);
  assert.equal(characterQuests(all,"npc","received").length,0);
  assert.equal(characterQuests(all,"npc","given").length,2);
  assert.equal(characterQuests(all,"p","given").length,0);
  assert.equal(characterQuests(all,"","received"),all);
  assert.equal(batch.records.length,2);
  assert.equal(batch.status,"available");
});
test("either role counts a self-assignment once",()=>{
  const own={...node,giverId:"player",records:[{assignee:"player",status:"active"}]};
  assert.equal(characterQuests([own],"player","both").length,1);
});
