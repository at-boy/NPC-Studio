const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const code=fs.readFileSync(__dirname+"/web/admin.js","utf8");
let output;
const {characterDetails}=vm.runInNewContext(code.slice(code.indexOf("function characterLinks"),code.indexOf("function npcEditor"))+";({characterDetails})",{
 data:{world:{timezone:"UTC"},logs:[{id:"saved"}],users:[]},
 esc:v=>String(v).replaceAll("<","&lt;"),passport:id=>id,eventPlace:id=>id||"Town Square",
 popup:(title,body)=>output=body,npcById:()=>true,button:(t,cmd,id)=>id,
 details:(title,body)=>title+body,empty:s=>s
});
test("character detail sections keep appointment, memory and relationship information distinct",()=>{
 const n={name:"Mira",schedule:[{date:"",time:"08:00",minutes:90,location:"",mandatory:true}],
 memories:[{text:"<test>",source_log:"saved"}],permanent:["Fixed"],archive:[{text:"Old"}],
 relationships:{Rowan:"Knows the harbour"},important:{Rowan:["Chart"]}};
 characterDetails(n,"appointments");
 assert.match(output,/Town Square.*Daily · 08:00 · 1 h 30 min.*Mandatory/s);
 characterDetails(n,"memories");
 for(const word of ["Fixed","Old","Chart","saved","&lt;test>"])assert.ok(output.includes(word));
 assert.ok(!output.includes("<test>"));
 characterDetails(n,"relationships");
 assert.match(output,/Rowan.*Knows the harbour.*Chart/s);
});
