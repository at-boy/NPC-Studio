const test=require("node:test");
const assert=require("node:assert/strict");
const {component,layout}=require("./web/quest-tree.js");
const nodes=[
  {id:"test",unlocks:["panel"]},
  {id:"inspect"},
  {id:"hear",requires:["inspect"]},
  {id:"panel",requires:["hear","test"]},
  {id:"rubbing",requires:["inspect"]},
  {id:"ink"}
];

test("branches and joins include the entire connected component, with no duplicate links",()=>{
  const selected=component(nodes,"rubbing");
  assert.deepEqual([...selected.keys()],["test","inspect","hear","panel","rubbing"]);
  assert.deepEqual([...selected.get("panel").prev],["test","hear"]);
  assert.deepEqual([...selected.get("inspect").next],["hear","rubbing"]);
  const graph=layout(selected);
  assert.deepEqual(graph,layout(component(nodes,"panel")));
  assert.equal(graph.edges.length,4);
  for(const {from,to,line,tip} of graph.edges){
    assert.ok(graph.boxes.get(from).x<graph.boxes.get(to).x);
    assert.doesNotMatch(line+tip,/NaN|undefined/);
  }
  assert.ok(graph.edges.find(e=>e.from==="test"&&e.to==="panel").lane>0);
  assert.notEqual(graph.boxes.get("hear").y,graph.boxes.get("rubbing").y);
});

test("isolated and missing quests have no invented relationships",()=>{
  assert.equal(layout(component(nodes,"ink")).edges.length,0);
  assert.equal(component(nodes,"missing").size,0);
  assert.equal(component([{id:"a",requires:["missing"]}],"a").get("a").prev.size,0);
});

test("cycles use the accessible prerequisite list instead of partial diagrams",()=>{
  assert.equal(layout(component([{id:"a",requires:["a"]}],"a")),null);
  const cyclic=[{id:"a",requires:["b"]},{id:"b",requires:["a","c"]},{id:"c"}];
  assert.equal(layout(component(cyclic,"c")),null);
});
