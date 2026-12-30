const test=require("node:test"),assert=require("node:assert/strict");
const src=require("node:fs").readFileSync(__dirname+"/web/admin.js","utf8");
const match=require("node:vm").runInNewContext(src.slice(src.indexOf("function matchingQuests"),src.indexOf("function questBoard"))+";matchingQuests");
test("assigned and voluntarily accepted are both active",()=>{
 const rows=[{status:"active",assigned:true},...["active","completed","abandoned","declined","offered"].map(status=>({status}))];
 assert.equal(match(rows,"all").length,6);
 assert.equal(match(rows,"active").length,2);
 for(const key of ["assigned","accepted","completed","abandoned","declined","offered"])assert.equal(match(rows,key).length,1);
});
