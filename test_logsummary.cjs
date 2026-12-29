// Run with node --test test_logsummary.cjs
const fs=require("node:fs");
const vm=require("node:vm");
const assert=require("node:assert/strict");
const test=require("node:test");
const source=fs.readFileSync(__dirname+"/web/admin.js","utf8");
const {summary}=vm.runInNewContext(source.slice(source.indexOf("const metricFormat="),source.indexOf("function showModelLogs"))+";({summary:logSummary})",{esc:String});
test("measurements do not count missing, failed or non-request entries as zeros",()=>{
  const data=Array.from({length:20},(_,i)=>({status:"complete",metrics:{request_bytes:15,elapsed_ms:i*10}}));
  data.push({status:"failed", metrics:{request_bytes:20,elapsed_ms:1000}},
            {status:"complete",metrics:{}},
            {status:"complete",metrics:{request_bytes:15,reconstructed:true}});
  const html=summary(data);
  assert.match(html,/22 model requests/);
  assert.match(html,/21 complete · 1 failed/);
  assert.match(html,/Average elapsed · 20 calls<\/small><strong>95 ms/);
  assert.match(html,/95th percentile · 20 calls<\/small><strong>180 ms/);
  assert.match(html,/Older request sizes are estimates/);
  assert.doesNotMatch(html,/NaN|undefined/);
  assert.match(summary([]),/No measured/);
});
