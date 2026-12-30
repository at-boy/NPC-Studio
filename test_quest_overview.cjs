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
