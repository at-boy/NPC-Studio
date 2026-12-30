const {test}=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm");
const src=require("node:fs").readFileSync(__dirname+"/web/admin.js","utf8");
const block=(a,b)=>src.slice(src.indexOf(a),src.indexOf(b));
const {routingPayload,routingForm,backendSummary,filterLogs,modelRoute,workloads}=vm.runInNewContext([
  block("const esc=","const when="),block("const option=","function toast("),
  block("const workloads=","function showModelLogs("),block("function modelRoute(","function modelLogCard("),
  "({routingPayload,routingForm,backendSummary,filterLogs,modelRoute,workloads})"
].join("\n"),{check:()=>""});
const backend={provider:"llama.cpp",endpoint:"http://localhost:18080",model:"<npc>"};
const defaults={provider:"llama.cpp",llama_model:"<npc>",ollama_model:"llm",
  routing:{mode:"legacy",fallback:true,primary:backend,secondary:{...backend,endpoint:"http://localhost:18082"},
    routes:Object.fromEntries(Object.keys(workloads).map(k=>[k,"primary"]))}};

test("single server preserves inactive settings and submits only the saved legacy defaults",()=>{
  const input=new Map(Object.entries({mode:"single",primary_provider:"ollama",primary_endpoint:" http://localhost:11435 ",primary_model:"qwen"}));
  const result=routingPayload(input,defaults);
  assert.equal(result.routing.primary.endpoint,"http://localhost:11435");
  assert.equal(result.routing.primary.provider,"ollama");
  assert.equal(result.routing.primary.model,"qwen");
  assert.equal(result.provider,defaults.provider);
  assert.equal(result.routing.secondary,defaults.routing.secondary);
  assert.equal(result.routing.routes,defaults.routing.routes);
  assert.equal(result.routing.mode,"single");
});
test("split form includes every workload, safely escapes field values and supports read-only trials",()=>{
  assert.deepEqual(Object.keys(workloads),["autonomous","memory","chat","chat_memory","narrator","reflection","authoring"]);
  const html=routingForm(defaults,true);
  assert.ok(html.includes("&lt;npc&gt;")&&!html.includes("<npc>"));
  assert.ok(html.includes("Save models")&&!routingForm(defaults,false).includes("Save models"));
  const values=new Map([["mode","split"],["fallback","on"]]);
  for(const key of ["primary","secondary"])for(const [k,v] of Object.entries(defaults.routing[key]))values.set(key+"_"+k,v);
  for(const k of Object.keys(workloads)){
    assert.ok(html.includes('name="route_'+k+'"'));
    values.set("route_"+k,k==="narrator"?"secondary":"primary");
  }
  assert.equal(routingPayload(values,defaults).routing.fallback,true);
  assert.equal(routingPayload(values,defaults).routing.routes.narrator,"secondary");
  values.delete("fallback");
  assert.equal(routingPayload(values,defaults).routing.fallback,false);
});
test("attempts retain fallback failures and parent validation failures without misattributing old logs",()=>{
  const attempt=(name,ms,status)=>({...backend,backend:name,status,metrics:{request_bytes:1,elapsed_ms:ms}});
  const logs=[{status:"complete",metrics:{request_bytes:1,elapsed_ms:10}},
    {status:"complete",workload:"chat",attempts:[attempt("primary",40,"failed"),attempt("secondary",60,"complete")]},
    {status:"failed",attempts:[attempt("secondary",600,"complete")]}];
  const html=backendSummary(logs);
  assert.ok(html.includes("Legacy · unmapped"));
  assert.ok(html.includes("2 attempts · 1 complete · 1 failed"));
  assert.ok(html.includes("1 attempt · 0 complete · 1 failed"));
  assert.ok(html.includes("60 ms")&&!html.includes("600 ms"));
  assert.ok(!html.includes("<npc>")&&!modelRoute(logs[1]).includes("<npc>"));
  assert.deepEqual(filterLogs(logs,"complete","primary"),[logs[1]]);
  assert.deepEqual(filterLogs(logs,"failed","secondary"),[logs[2]]);
  assert.deepEqual(filterLogs(logs,"all","fallback"),[logs[1]]);
  assert.deepEqual(filterLogs(logs,"all","legacy"),[logs[0]]);
});
