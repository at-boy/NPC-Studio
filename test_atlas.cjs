const {test}=require('node:test');
const assert=require('node:assert/strict');
const Atlas=require('node:vm').runInNewContext(require('node:fs').readFileSync('web/atlas.js','utf8')+';Atlas');
const time=h=>Date.parse('2026-12-31T'+h+':00+01:00');
const dock={path:[['g','Glassport']]},boat={path:[['b','Heron']]},quay={path:[['q','Cinder Quay']]};
const trip={...boat,voyage:{origin:'g',destination:'q'},passage:'Glassport → Cinder Quay'};
const state={start:time('14:30'),current:{'person:a':{kind:'NPC',name:'Ada',...quay},'item:x':{name:'Book',...dock}},
  places:[{id:'g',name:'Glassport'},{id:'q',name:'Cinder Quay'},{id:'b',vehicle:'ship',name:'Heron',parent:'q'},{id:'forge',parent:'q',name:'North Foundry'}]};
function event(subject,t,origin,destination,seq){
  return {subject,at:new Date(time(t)).toISOString(),origin,destination,seq};
}
test('legacy passengers board before sailing and stay on board until leaving',()=>{
  const idx=Atlas.indexHistory([event('person:a','07:00',dock,boat),event('vehicle:b','08:00',dock,trip),
    event('vehicle:b','10:00',trip,quay),event('person:a','10:30',boat,quay),
    event('person:a','11:00',quay,{path:[['forge','North Foundry']]})]);
  const frame=h=>Atlas.replay({...state,start:new Date(state.start).toISOString()},idx,time(h));
  assert.equal(Atlas.describe(frame('07:30').get('person:a')),'Glassport › Heron');
  assert.equal(frame('09:00').get('person:a').voyage.origin,'g');
  assert.equal(Atlas.describe(frame('10:00').get('person:a')),'Cinder Quay › Heron');
  assert.equal(Atlas.describe(frame('11:00').get('person:a')),'Cinder Quay › North Foundry');
  assert.equal(frame('07:00').has('item:x'),false);
});
test('replay of additions, transfers, removals and simultaneous changes never mutates live state',()=>{
  const s={...state,start:new Date(state.start).toISOString()},original=JSON.stringify(s);
  const idx=Atlas.indexHistory([event('item:x','16:00',null,dock,1),event('item:y','16:30',dock,boat,2),
    event('item:y','16:30',boat,quay,3),event('item:y','17:00',quay,null,4)]);
  assert.equal(Atlas.replay(s,idx,time('15:00')).has('item:x'),false);
  assert.equal(Atlas.replay(s,idx,time('15:00')).get('item:y'),dock);
  assert.equal(Atlas.replay(s,idx,time('16:30')).get('item:y'),quay);
  assert.equal(Atlas.replay(s,idx,time('17:00')).has('item:y'),false);
  assert.equal(JSON.stringify(s),original);
});
test('world clock independent of viewer zone, invalid daylight-saving times rejected',()=>{
  const c=new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Copenhagen',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  assert.equal(Atlas.worldTime(c,'2026-12-31T09:00'),time('09:00'));
  assert.ok(Number.isNaN(Atlas.worldTime(c,'2026-03-29T02:30')));
});

test('population includes players and nested NPCs without counting inventory or vehicles',()=>{
  const rows=new Map([
    ['person:a',{kind:'NPC',path:[['g','Glassport'],['inn','Inn'],['room','Room']]}],
    ['person:b',{kind:'Player',...dock}],
    ['person:c',{kind:'Player',path:[['','Town Square']]}],
    ['vehicle:b',{kind:'Vehicle',...dock}],
    ['item:book',{kind:'Object',...dock}],
    ['stock:coin',{kind:'Supply',qty:200,...dock}]
  ]);
  const totals=Atlas.population(rows);
  assert.equal(totals.get('g').NPC,1);
  assert.equal(totals.get('g').Player,1);
  assert.equal(totals.get('inn').NPC,1);
  assert.equal(totals.get('room').Player,0);
  assert.equal(totals.get('').Player,1);
});

test('passengers count at the correct port only while docked during replay',()=>{
  const atDock={kind:'Player',path:[...dock.path,...boat.path]};
  const sailing={kind:'Player',...trip};
  const arrived={kind:'Player',path:[...quay.path,...boat.path]};
  const idx=Atlas.indexHistory([event('person:p','16:00',atDock,sailing,1),event('person:p','17:00',sailing,arrived,2)]);
  const s={...state,start:new Date(state.start).toISOString(),current:{'person:p':arrived}};
  const frame=h=>Atlas.population(Atlas.replay(s,idx,time(h)));
  assert.equal(frame('15:00').get('g').Player,1);
  assert.equal(frame('16:30').get('b').Player,1);
  assert.equal(frame('16:30').size,1);
  assert.equal(frame('17:00').get('q').Player,1);
});
