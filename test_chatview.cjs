const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const code=fs.readFileSync(__dirname+"/web/admin.js","utf8");
const {chatRoster,chatMatches}=vm.runInNewContext(code.slice(code.indexOf("function chatRoster("),code.indexOf("function showChats("))+";({chatRoster,chatMatches})");
const s={npcs:["a","b"],players:["c"],location_name:"Harbour",messages:[{sender:"a",speech:"Tides"},{sender:"system",action:"Travel"}]};
test("private group membership includes silent participants, not system notices",()=>{
  const ids=chatRoster(s);
  assert.deepEqual([...ids],["a","b","c"]);
  const row={s,ids,names:"A B C"};
  assert.ok(chatMatches(row,["b","c"],"group","tides"));
  assert.ok(chatMatches(row,["c"],"private","harbour"));
  assert.ok(!chatMatches(row,["b","d"],"group",""));
  assert.ok(!chatMatches(row,[],"pair",""));
  assert.ok(!chatMatches(row,[],"public",""));
});
test("rooms retain past speakers without counting bystanders or solo events",()=>{
  const room={...s,room:true,public:true,messages:[...s.messages,{sender:"x",action:"waves"}]};
  assert.deepEqual([...chatRoster(room)],["a","x"]);
  for(const extra of [{ambient:true},{narrator:true},{messages:[]},{room:true}])
    assert.equal(chatRoster({...s,...extra}).length,0);
});
