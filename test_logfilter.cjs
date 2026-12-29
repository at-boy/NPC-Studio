const test=require("node:test"),assert=require("node:assert/strict");
const src=require("node:fs").readFileSync(__dirname+"/web/admin.js","utf8");
test("failed, cancelled, combined and all statuses before pagination",()=>{
 const filter=require("node:vm").runInNewContext(src.slice(src.indexOf("function filterLogs("),src.indexOf("function showModelLogs("))+";filterLogs");
 const rows=[{status:"cancelled"},{status:"failed"},...Array.from({length:60},()=>({status:"complete"}))];
 assert.deepEqual(filter(rows,"issues"),rows.slice(0,2));
 assert.deepEqual(filter(rows,"failed"),[rows[1]]);
 assert.deepEqual(filter(rows,"cancelled"),[rows[0]]);
 assert.equal(filter(rows,"complete").length,60);
 assert.equal(filter(rows,"all").length,62);
 assert.equal(filter(rows.slice(2),"issues").length,0);
});
