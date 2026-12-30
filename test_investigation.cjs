const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm"),fs=require("node:fs");
const code=name=>fs.readFileSync(__dirname+"/web/"+name+".js","utf8");
const {matching,neighbors}=vm.runInNewContext(code("investigation")+";Investigation");
const investigation={
  commissions:[
    {id:"a",giver:"b",chain:"Rescue",title:"Signal",requires:[],issued:["id"],eligible:[],status:"active",blockers:[]},
    {id:"b",giver:"a",chain:"Foundry",title:"Ring the bell",requires:["a"],issued:[],eligible:["b"],status:"blocked",blockers:["Unfinished"]},
    {id:"c",giver:"a",chain:"Rescue",title:"Listen",requires:["b"],issued:[],eligible:[],status:"available",blockers:[]}
  ],
  facts:[
    {id:"f",topic:"Who rang the bell",text:"A traveller",sources:["a"],holders:["a","b"],conflict:"bell"},
    {id:"g",topic:"Who rang the bell",text:"A local",sources:["b"],holders:["b"],conflict:"bell"},
    {id:"h",topic:"Time",text:"Before dusk",sources:["c"],holders:["c"]}
  ],
  events:[
    {kind:"investigate",actor:"b",fact:"f"},
    {kind:"share",actor:"a",target:"b",fact:"f",origins:["c"]},
    {kind:"introduce",actor:"a",target:"b",other:"c"}
  ],
  beliefs:{b:{f:"doubt",g:"believe"}}
};
const ids=(view,filters)=>matching(view,investigation,filters).map(v=>v.id||v.kind);

test("dependency graph, unissued commissions and blockers remain independently discoverable",()=>{
 const c=investigation.commissions;
 const graph=neighbors(c,c[1]);
 assert.equal(graph.incoming[0].id,"a");
 assert.equal(graph.outgoing[0].id,"c");
 assert.deepEqual(ids("commissions",{scope:"unissued"}),["b","c"]);
 assert.deepEqual(ids("commissions",{scope:"blockers",actor:"b"}),["b"]);
 assert.deepEqual(ids("commissions",{query:"sigNAL",chain:"Rescue"}),["a"]);
});
test("knowledge distinguishes possession, origin, stance and conflicting accounts",()=>{
 assert.deepEqual(ids("knowledge",{scope:"conflicts"}),["f","g"]);
 assert.deepEqual(ids("knowledge",{scope:"source",actor:"b"}),["g"]);
 assert.deepEqual(ids("knowledge",{scope:"doubt",actor:"b"}),["f"]);
 assert.deepEqual(ids("knowledge",{actor:"a"}),["f"]);
});
test("provenance includes original sources and introductions, newest first",()=>{
 assert.deepEqual(ids("provenance",{actor:"c"}),["introduce","share"]);
 assert.deepEqual(ids("provenance",{kind:"share",actor:"b",fact:"f"}),["share"]);
 assert.equal(investigation.events[0].kind,"investigate");
});
test("player step labels never reveal answers or secret IDs",()=>{
 const q=vm.runInNewContext(code("quests")+";QuestBook");
 const o={people:[{id:"b",name:"Bram"},{id:"a",name:"Ada"}],items:[],facts:investigation.facts};
 assert.equal(q.stepLabel({kind:"introduce",target:"a",other:"b"},o),"Introduce Ada to Bram");
 for(const kind of ["learn","confirm","inform","investigate","report"]){
   const label=q.stepLabel({kind,fact:"f",target:"b"},o);
   assert.match(label,/Who rang the bell/);
   assert.doesNotMatch(label,/traveller/);
 }
 assert.equal(q.stepLabel({kind:"recruit",commission:"SECRET",topic:"The bell"},o),"Recruit for The bell");
});
