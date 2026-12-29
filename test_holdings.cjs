const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const code=fs.readFileSync(__dirname+"/web/admin.js","utf8");
const items=[
 {id:"chest",holder:"person:mira"},
 {id:"bag",holder:"item:chest"},
 {id:"coin",holder:"item:bag",owner:"trix"},
 {id:"ink",holder:"place:library",owner:"mira"},
 {id:"note",holder:"item:ink",owner:"mira"},
 {id:"other",holder:"person:trix"}
];
const {holdings}=vm.runInNewContext(code.slice(code.indexOf("function holdings("),code.indexOf("function inspectHoldings("))+";({holdings})",{itemList:()=>items});
test("distinguish quantities, nested possessions and items owned elsewhere",()=>{
 const h=holdings({id:"mira",inventory:{coin:6,tea:0}});
 assert.equal(h.count,9);
 assert.equal(h.carried[2].containers.map(i=>i.id).join("/"),"chest/bag");
 assert.equal(h.elsewhere.length,2);
 assert.equal(h.elsewhere[1].holder,"place:library");
 assert.equal(holdings({id:"trix"}).count,1);
 assert.equal(holdings({id:"nobody"}).count,0);
});
