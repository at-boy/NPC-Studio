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

function editors(){
  class Element{
    constructor(tag){this.tag=tag;this.children=[];this.value=""}
    append(...children){
      for(const child of children){
        if(!this.children.length&&this.tag==="select")this.value=child.value;
        child.parentNode=this;this.children.push(child);
      }
    }
    replaceChildren(){this.children=[];this.value=""}
    setAttribute(k,v){this[k]=v}
    all(){return [this,...this.children.flatMap(c=>c.all())]}
    field(label){return this.all().find(e=>e.tag==="label"&&e.textContent===label).children[0]}
    click(text){this.all().find(e=>e.tag==="button"&&e.textContent===text).onclick()}
    boxes(){return this.all().filter(e=>e.type==="checkbox")}
  }
  return vm.runInNewContext(code("quests")+"\n"+code("investigation")+";({QuestBook,Investigation})",{
    document:{createElement:t=>new Element(t)},Option:class extends Element{
      constructor(n,v){super("option");this.value=v;this.textContent=n}
    }
  });
}
const options={
  facts:investigation.facts,commissions:[{id:"job",giver:"discovery",title:"Read the diary"}],
  people:[{id:"a",name:"Dara",kind:"npc"},{id:"b",name:"Ewan",kind:"npc"}],
  places:[{id:"",name:"Town square"}],items:[{id:"book",name:"Diary"}],
  copies:[{id:"book",name:"Diary",writable:true},{id:"wagon",name:"Cart",writable:false}],
  discoveries:[{item:"book",kind:"read",facts:["f"],commissions:["job"]}]
};
const plain=value=>JSON.parse(JSON.stringify(value));
test("knowledge creation distinguishes sources and people told, edits preserve source identity",()=>{
  const {Investigation}=editors();
  let saved;
  const form=Investigation.claimEditor(options,null,b=>saved=b);
  form.field("Topic").value="Price";form.field("Account").value="Ten coins";
  form.click("Create knowledge");
  assert.deepEqual(plain(saved),{topic:"Price",text:"Ten coins",importance:"normal",conflict:"",sources:[],initial:[]});
  const [a,b,c,d]=form.boxes();
  assert.ok(c.disabled&&d.disabled);
  a.checked=true;a.onchange();d.checked=true;
  assert.ok(c.disabled&&!d.disabled);
  form.click("Create knowledge");
  assert.deepEqual(plain(saved.sources),["a"]);assert.deepEqual(plain(saved.initial),["b"]);
  const edit=Investigation.claimEditor(options,options.facts[0],b=>saved=b);
  edit.field("Account").value="A ferryman";edit.click("Save changes");
  assert.equal(saved.id,"f");assert.equal(saved.text,"A ferryman");
  assert.ok(!("sources" in saved)&&!("initial" in saved));
});
test("discovery links load existing selections and stay scoped to the copy and action",()=>{
  const {Investigation}=editors();
  let saved;
  const form=Investigation.discoveryEditor(options,null,b=>saved=b);
  form.click("Save discovery links");
  assert.deepEqual(plain(saved),options.discoveries[0]);
  const kind=form.field("Discovery action");
  kind.value="examine";kind.onchange();
  form.click("Save discovery links");
  assert.deepEqual(plain(saved),{item:"book",kind:"examine",facts:[],commissions:[]});
  const item=form.field("Specific object");
  item.value="wagon";item.onchange();
  assert.equal(kind.children.length,1);
  form.boxes()[1].checked=true;
  form.click("Save discovery links");
  assert.deepEqual(plain(saved),{item:"wagon",kind:"examine",facts:["g"],commissions:[]});
});
test("document quests round-trip all step kinds without exposing answers",()=>{
  const {QuestBook}=editors();
  const steps=[{kind:"read",item:"book"},{kind:"locate",item:"wagon"},{kind:"examine",item:"wagon"},
    {kind:"document",item:"book",fact:"f"},{kind:"publish",item:"book",target:"",fact:"f"},
    {kind:"deliver_document",item:"book",target:"b"}];
  let result;
  const form=QuestBook.editor(options,true,b=>result=b,{title:"New quest",steps});
  form.click("Create quest");
  assert.deepEqual(plain(result.steps),steps);
  for(const s of steps)assert.doesNotMatch(QuestBook.stepLabel(s,options),/traveller|undefined/);
  assert.match(QuestBook.stepLabel(steps[4],options),/Town square/);
});
test("discovery commissions hide NPC duties and keep acceptance voluntary",()=>{
  const {QuestBook}=editors();
  let result;
  const form=QuestBook.editor({...options,keepers:options.people,hours:3},true,b=>result=b,null,true);
  const giver=form.field("Quest giver");
  form.field("Obligation to offer").value="yes";
  giver.value="discovery";giver.onchange();
  form.click("Create commission");
  assert.equal(result.giver,"discovery");assert.equal(result.required,false);
  assert.equal(result.policy,"first");
});
