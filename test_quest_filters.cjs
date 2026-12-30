const test=require("node:test"),assert=require("node:assert/strict");
const src=require("node:fs").readFileSync(__dirname+"/web/admin.js","utf8");
const match=require("node:vm").runInNewContext(src.slice(src.indexOf("function matchingQuests"),src.indexOf("function questBoard"))+";matchingQuests");
test("assigned and voluntarily accepted are both active",()=>{
 const rows=[{status:"active",assigned:true},...["active","completed","abandoned","declined","offered"].map(status=>({status}))];
 assert.equal(match(rows,"all").length,6);
 assert.equal(match(rows,"active").length,2);
 for(const key of ["assigned","accepted","completed","abandoned","declined","offered"])assert.equal(match(rows,key).length,1);
});
test("character journal scopes received and issued records and filters their statuses",()=>{
 const byCharacter=require("node:vm").runInNewContext(src.slice(src.indexOf("function matchingQuests"),src.indexOf("function showCharacterQuests"))+";characterQuests");
 const rows=[
   {issuer:"admin",assignee:"a",status:"active",assigned:true},
   {issuer:"a",assignee:"b",status:"offered"},
   {issuer:"a",assignee:"a",status:"completed"},
   {issuer:"admin",assignee:"b",status:"active",assigned:true},
   {issuer:"discovery",assignee:"a",status:"active"}
 ];
 assert.equal(byCharacter(rows,"a","all","all").length,4);
 assert.equal(byCharacter(rows,"a","issuer","offered")[0],rows[1]);
 assert.equal(byCharacter(rows,"a","assignee","assigned")[0],rows[0]);
 assert.equal(byCharacter(rows,"a","assignee","accepted")[0],rows[4]);
 assert.equal(byCharacter(rows,"a","issuer","active").length,0);
 assert.equal(byCharacter(rows,"a","all","completed").length,1);
});
