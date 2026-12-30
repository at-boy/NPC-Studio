const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm"),fs=require("node:fs");
const code=fs.readFileSync(__dirname+"/web/admin.js","utf8");
const chat=fs.readFileSync(__dirname+"/web/chat.js","utf8");

test("work editor serializes selected weekdays and booleans and supports clearing shifts",()=>{
  const rows=[{location:"port",Mon:true,Tue:false,Fri:true,required:false,travel:true}];
  const previous=[{location:"forge"}];
  const payload=vm.runInNewContext(code.slice(code.indexOf("const workDays="),code.indexOf("function rhythmEditor"))+";workPayload",{
    $:()=>null,npcById:()=>({workplaces:previous}),rowsValue:()=>rows
  });
  assert.deepEqual(JSON.parse(JSON.stringify(payload("elin"))),{
    id:"elin",previous,workplaces:[{location:"port",days:[0,4],required:false,travel:true}]
  });
  rows.pop();
  assert.equal(payload("elin").workplaces.length,0);
});

test("players see local posted hours and break times in scene details",()=>{
  const lines=[];
  vm.runInNewContext(chat.slice(chat.indexOf("function sceneDetails"),chat.indexOf("function options("))+";sceneDetails()",{
    data:{opening_hours:[{days:["Mon"],start:"21:00",end:"05:00",break_start:"23:00",break_end:"01:00",open:false,facilities:"Dry dock"}]},
    scene:()=>({w:{},places:[],chain:[],events:[]}),active:()=>null,
    el:(tag,text)=>tag==="section"?{append:x=>lines.push(x)}:text,showModal:()=>{}
  });
  assert.ok(lines.includes("Closed · Mon · 21:00–05:00 · Break 23:00–01:00 · Dry dock"));
});
