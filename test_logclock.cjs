const fs=require("node:fs");
const vm=require("node:vm");
const assert=require("node:assert/strict");
const test=require("node:test");
const source=fs.readFileSync(__dirname+"/web/admin.js","utf8");
const {card,clocks}=vm.runInNewContext(source.slice(source.indexOf("function modelLogTimes("),source.indexOf("function modelMetrics("))+";({card:modelLogCard,clocks:modelLogTimes})",
  {esc:String,passport:String,button:()=>"",data:{world:{timezone:"Asia/Tokyo"}}});
test("cards and inspection display world and browser time with seconds",()=>{
  const entry={world_time:"2027-01-05T05:34:12Z",real_time:"2026-12-29T23:12:34Z",real_time_source:"request"};
  const html=card(entry);
  assert.ok(html.includes(clocks(entry)));
  assert.match(html,/World time.*14:34:12/);
  const local=new Date(entry.real_time).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"long",hourCycle:"h23"});
  assert.ok(html.includes("Real time · "+local));
  assert.match(source,/modelLogTimes\(detail\)/);
});
test("historical sources are identified and missing dates explicit",()=>{
  const real_time="2026-12-29T23:12:34Z";
  assert.match(clocks({real_time,real_time_source:"provider"}),/provider timestamp/);
  assert.match(clocks({real_time,real_time_source:"saved"}),/approximate file save time/);
  const absent=clocks({world_time:null,real_time:null});
  assert.match(absent,/World time · Unavailable/);
  assert.match(absent,/Real time · Unavailable/);
  assert.doesNotMatch(clocks({real_time:"bad"}),/1970|Invalid Date/);
});
