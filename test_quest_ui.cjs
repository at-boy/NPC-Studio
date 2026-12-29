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
