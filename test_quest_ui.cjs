const test=require("node:test"),assert=require("node:assert/strict");
const book=require("node:vm").runInNewContext(require("node:fs").readFileSync(__dirname+"/web/quests.js","utf8")+";QuestBook");
test("quest delivery distinguishes places and people and shows partial quantities",()=>{
 const options={people:[{id:"m",name:"Mira"}],places:[{id:"",name:"Square"}],items:[{id:"i",name:"Ink"}]};
 const step={kind:"deliver",item:"i",quantity:2,target:"m",delivered:1};
 assert.equal(book.stepLabel(step,options),"Deliver 2 × Ink to Mira · 1 delivered");
 assert.equal(book.stepLabel({...step,target:"place:"},options),"Deliver 2 × Ink to Square · 1 delivered");
});
