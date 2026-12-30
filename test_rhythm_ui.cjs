const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm"),fs=require("node:fs");
const code=fs.readFileSync(__dirname+"/web/admin.js","utf8");
const {lightSegments,phaseLabel,rhythmLine,conditionLine}=vm.runInNewContext(
  code.slice(code.indexOf("const rhythms="),code.indexOf("function showCondition"))+
  ";({lightSegments,phaseLabel,rhythmLine,conditionLine})",
  {data:{world:{timezone:"Europe/Copenhagen"}}}
);

test("daylight strip covers a complete day including dusk and dawn",()=>{
  const parts=lightSegments("06:00","18:00",60);
  assert.equal(parts.map(s=>s.phase+" "+s.minutes).join(", "),"night 300, dawn 60, day 720, dusk 60, night 300");
  assert.equal(lightSegments("06:00","18:00",0).reduce((total,s)=>total+s.minutes,0),1440);
  assert.match(phaseLabel({phase:"night",sunrise:"06:00",sunset:"18:00"}),/Night.*06:00.*18:00/);
});
test("daylight preview rejects missing, impossible and overlapping times",()=>{
  for(const [a,b,t] of [["06:00","06:00",0],["00:00","22:00",60],["","12:00",0],["24:00","20:00",15],["06:00","18:00",-1],["06:00","18:00",181]]){
    assert.throws(()=>lightSegments(a,b,t));
  }
});
test("condition and rhythm show local wake checks, reason, and custom hours",()=>{
  const p={rhythm:{kind:"cycle",awake_hours:72,sleep_hours:16},condition:{
    state:"sleeping",fatigue:24,wake_at:"2027-01-03T08:30:00+00:00",wake_reason:"Meet the ferry"}};
  assert.match(conditionLine(p),/Next wake check.*09:30.*Meet the ferry/);
  assert.match(rhythmLine(p),/72.*16/);
  assert.match(rhythmLine({rhythm:{kind:"nocturnal"}}),/Nocturnal/);
  assert.match(rhythmLine({}),/Flexible/);
});
test("daylight can extend across midnight",()=>{
  const parts=lightSegments("21:00","05:00",30);
  assert.equal(parts.map(s=>s.phase+" "+s.minutes).join(", "),"day 300, dusk 30, night 900, dawn 30, day 180");
});
