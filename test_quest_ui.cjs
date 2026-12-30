const test=require("node:test"),assert=require("node:assert/strict");
const book=require("node:vm").runInNewContext(require("node:fs").readFileSync(__dirname+"/web/quests.js","utf8")+";QuestBook");
test("quest delivery distinguishes places and people and shows partial quantities",()=>{
 const options={people:[{id:"m",name:"Mira"}],places:[{id:"",name:"Square"}],items:[{id:"i",name:"Ink"}]};
 const step={kind:"deliver",item:"i",quantity:2,target:"m",delivered:1};
 assert.equal(book.stepLabel(step,options),"Deliver 2 × Ink to Mira · 1 delivered");
 assert.equal(book.stepLabel({...step,target:"place:"},options),"Deliver 2 × Ink to Square · 1 delivered");
});
test("only actual incoming offers trigger a notification, never speech or outgoing offers",()=>{
 const src=require("node:fs").readFileSync(__dirname+"/web/chat.js","utf8");
 const incoming=require("node:vm").runInNewContext(src.slice(src.indexOf("function incomingQuests"))+";incomingQuests");
 const player={user:{id:"trix"},quests:[{assignee:"elin",status:"offered"},{assignee:"trix",status:"active"}]};
 assert.equal(incoming(player).length,0);
 player.quests.push({assignee:"trix",status:"offered"});
 assert.equal(incoming(player).length,1);
 assert.equal(incoming({...player,user:null}).length,0);
});
test("quest badges distinguish admin assignments from accepted offers and resolved work",()=>{
 for(const [status,label] of Object.entries({active:"Accepted",offered:"Offered",declined:"Declined",abandoned:"Abandoned",completed:"Resolved"}))
   assert.equal(book.statusLabel({status}),label);
 assert.equal(book.statusLabel({status:"active",assigned:true}),"Assigned");
 assert.equal(book.statusLabel({status:"completed",assigned:true}),"Resolved");
});
test("reuse posts independent recipients and editable steps without the original history",()=>{
 const fields=[];
 class Element{
   constructor(tag){this.tag=tag;this.children=[];this.value="";fields.push(this)}
   append(...children){for(const c of children){c.parentNode=this;this.children.push(c)}}
   replaceChildren(){this.children=[]}
 }
 const ui=require("node:vm").runInNewContext(require("node:fs").readFileSync(__dirname+"/web/quests.js","utf8")+";QuestBook",
   {document:{createElement:t=>new Element(t)},Option:class{constructor(n,v){this.value=v}}});
 const opts={people:[{id:"a",name:"Nessa",kind:"npc"},{id:"b",name:"Trix",kind:"player"},{id:"c",name:"Rowan",kind:"npc",support_only:true},{id:"d",name:"Elin",kind:"npc"}],places:[{id:"",name:"Town"}],items:[]};
 const src={id:"old",assignee:"a",status:"completed",title:"Supplies",history:[{}],
   steps:[{kind:"visit",target:""},{kind:"deliver",item:"missing",quantity:2,target:"place:",delivered:2,placed:["1","2"]},
     {kind:"message",target:"c",message:"News"}]};
 let result;
 ui.editor(opts,true,b=>result=b,src);
 const boxes=fields.filter(x=>x.type==="checkbox");
 assert.equal(boxes.length,3);
 assert.ok(!boxes.some(box=>box.value==="c"));
 assert.ok(boxes.every(x=>!x.checked));
 boxes.slice(0,2).forEach(x=>{x.checked=true;x.onchange?.()});
 fields.find(x=>x.value==="Supplies").value="Supplies again";
 fields.find(x=>x.tag==="button"&&x.textContent==="Create quest").onclick();
 assert.deepEqual(JSON.parse(JSON.stringify(result)),{title:"Supplies again",assignees:["a","b"],
   steps:[{kind:"visit",target:""},{kind:"deliver",item:"missing",quantity:2,target:"place:"},
     {kind:"message",target:"c",message:"News"}]});
 assert.equal(src.title,"Supplies");
});
test("reoffer only appears for pending administrator offers to NPCs",()=>{
 const people=[{id:"a",kind:"npc"},{id:"b",kind:"player"}];
 const q={issuer:"admin",assignee:"a",status:"offered"};
 assert.equal(book.canReoffer(q,people),true);
 for(const edit of [{issuer:"b"},{assignee:"b"},{status:"declined"},{status:"active"},{status:"completed"}])
   assert.equal(book.canReoffer({...q,...edit},people),false);
});
