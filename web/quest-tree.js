"use strict";
const QuestTree=(()=>{
  // Build both directions once. Extra branches leading into the same quest
  // belong to the same diagram, even when the list is filtered.
  function component(nodes,selected){
    const graph=new Map(nodes.map(node=>[node.id,{node,prev:new Set(),next:new Set()}]));
    function link(from,to){
      if(!graph.has(from)||!graph.has(to))return;
      graph.get(from).next.add(to);
      graph.get(to).prev.add(from);
    }
    for(const n of nodes){
      for(const id of n.requires||[])link(id,n.id);
      for(const id of n.unlocks||[])link(n.id,id);
    }
    const seen=new Set();
    if(graph.has(selected))seen.add(selected);
    for(const id of seen){
      const entry=graph.get(id);
      for(const other of [...entry.prev,...entry.next])seen.add(other);
    }
    // Preserve catalogue order so selecting a neighbour never rearranges the diagram.
    return new Map([...graph].filter(([id])=>seen.has(id)));
  }

  const width=196,height=108,gap=64,row=124,pad=14;
  function layout(group){
    const pending=new Map(),layers=[];
    for(const [id,n] of group)pending.set(id,n.prev.size);
    let roots=[...group.keys()].filter(id=>!pending.get(id));
    while(roots.length){
      layers.push(roots);
      const ready=[];
      for(const id of roots){
        pending.delete(id);
        for(const target of group.get(id).next){
          pending.set(target,pending.get(target)-1);
          if(!pending.get(target))ready.push(target);
        }
      }
      roots=ready;
    }
    if(pending.size)return null;
    const boxes=new Map(),edges=[];
    const rows=Math.max(0,...layers.map(layer=>layer.length));
    layers.forEach((layer,column)=>layer.forEach((id,index)=>{
      boxes.set(id,{x:pad+column*(width+gap),y:pad+row*(index+(rows-layer.length)/2)});
    }));
    // Route long links above intermediate columns, never through another title.
    let lanes=0;
    for(const [from,entry] of group){
      for(const to of entry.next){
        const lane=boxes.get(to).x-boxes.get(from).x>width+gap?++lanes:0;
        edges.push({from,to,lane});
      }
    }
    const head=lanes?lanes*9+12:0;
    for(const box of boxes.values())box.y+=head;
    for(const edge of edges){
      const a=boxes.get(edge.from),b=boxes.get(edge.to);
      const x=a.x+width,y=a.y+height/2,end=b.x-2,mid=b.y+height/2;
      if(edge.lane){
        const top=edge.lane*9;
        edge.line='M'+x+' '+y+' H'+(x+18)+' V'+top+' H'+(end-18)+' V'+mid+' H'+(end-7);
      }else{
        edge.line='M'+x+' '+y+' C'+(x+gap/2)+' '+y+' '+(end-gap/2)+' '+mid+' '+(end-7)+' '+mid;
      }
      edge.tip='M'+end+' '+mid+' l-8 -5 v10 z';
    }
    return {boxes,edges,w:2*pad+layers.length*(width+gap)-gap,h:head+2*pad+rows*row-(row-height)};
  }

  function el(tag,cls,text){
    const node=document.createElement(tag);
    node.className=cls;
    if(text!=null)node.textContent=text;
    return node;
  }
  function svgEl(tag,attrs){
    const element=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs))element.setAttribute(k,v);
    return element;
  }
  function render(container,nodes,selected,onSelect){
    const group=component(nodes,selected);
    const previous=container.querySelector(".qt-scroll");
    const focus=previous?.contains(document.activeElement);
    const old=previous?.querySelector('[aria-current="true"]');
    const keep=old?.dataset.id===selected;
    const left=previous?.scrollLeft,top=previous?.scrollTop;
    container.replaceChildren();
    if(!group.size)return;
    const diagram=layout(group);
    if(group.size===1&&diagram){
      container.append(el("p","qt-note","Standalone quest · No prerequisites or follow-up quests."));
      return;
    }
    const scroll=el("div","qt-scroll");
    scroll.setAttribute("role","region");
    scroll.setAttribute("aria-label","Quest dependencies");
    const note=el("p","qt-note",diagram?
      group.size+" linked quests · Arrows point from each prerequisite to the quest it unlocks.":
      "Circular dependency detected. Review the prerequisites listed below.");
    container.append(note,scroll);
    let canvas=scroll;
    if(diagram){
      canvas=el("div","qt-canvas");
      canvas.style.width=diagram.w+"px";
      canvas.style.height=diagram.h+"px";
      const paths=svgEl("svg",{width:diagram.w,height:diagram.h,"aria-hidden":"true"});
      const nearby=edge=>edge.from===selected||edge.to===selected;
      for(const edge of diagram.edges.sort((a,b)=>Number(nearby(a))-Number(nearby(b)))){
        const link=svgEl("g",{class:nearby(edge)?"qt-near":"qt-far"});
        link.append(svgEl("path",{d:edge.line,fill:"none",stroke:"currentColor"}),
                    svgEl("path",{d:edge.tip,fill:"currentColor"}));
        paths.append(link);
      }
      canvas.append(paths);
      scroll.append(canvas);
    }else scroll.classList.add("qt-cycle");
    let current;
    const order=diagram?diagram.boxes.keys():group.keys();
    for(const id of order){
      const {node,prev}=group.get(id);
      const btn=el("button","qt-node");
      btn.type="button";
      btn.title=node.title;
      btn.dataset.id=id;
      btn.onclick=()=>onSelect(id);
      if(id===selected){
        btn.setAttribute("aria-current","true");
        current=btn;
      }
      const badge=el("span","qt-state",node.status);
      badge.dataset.status=node.status;
      btn.append(badge,el("span","qt-title",node.title));
      const info=prev.size?"Requires "+[...prev].map(k=>group.get(k).node.title).join(" · "):"No prerequisites";
      if(diagram){
        btn.setAttribute("aria-description",info);
        const box=diagram.boxes.get(id);
        Object.assign(btn.style,{left:box.x+"px",top:box.y+"px",width:width+"px",height:height+"px"});
      }else btn.append(el("small","",info));
      canvas.append(btn);
    }
    // Never scroll the enclosing page when selecting an item or polling.
    scroll.scrollLeft=keep?left:current.offsetLeft+(current.offsetWidth-scroll.clientWidth)/2;
    scroll.scrollTop=keep?top:current.offsetTop+(current.offsetHeight-scroll.clientHeight)/2;
    if(focus)current.focus({preventScroll:true});
  }
  return {render,component,layout};
})();
if(typeof module!=="undefined")module.exports=QuestTree;
