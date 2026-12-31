// Coordinates are horizontal plan metres, with counterclockwise exterior rings.
export const EPS = 1e-7;
export const area = ring => ring.reduce((sum,p,i) => {
  const q=ring[(i+1)%ring.length];
  return sum+(p[0]-ring[0][0])*(q[1]-ring[0][1])-(p[1]-ring[0][1])*(q[0]-ring[0][0]);
},0)/2;

export function inside(ring,x,y) {
  let result=false;
  for(let i=0;i<ring.length;i++){
    const a=ring[i], b=ring[(i+1)%ring.length];
    if((a[1]>y)!==(b[1]>y) && x<a[0]) result=!result;
  }
  return result;
}

function valid(ring) {
  if(ring.length<4 || area(ring)<=EPS) return false;
  const n=ring.length;
  for(let i=0;i<n;i++){
    const a=ring[i],b=ring[(i+1)%n];
    if((a[0]===b[0])===(a[1]===b[1])) return false;
    for(let j=i+2;j<n;j++){
      if(i===0 && j===n-1) continue;
      const c=ring[j],d=ring[(j+1)%n];
      const separated=[0,1].some(k=>Math.max(a[k],b[k])<Math.min(c[k],d[k])-EPS ||
        Math.max(c[k],d[k])<Math.min(a[k],b[k])-EPS);
      if(!separated) return false;
    }
  }
  return true;
}

export function offsetRing(ring, distances) {
  const shifted=ring.map((p,i)=>{
    const prev=(i+ring.length-1)%ring.length, a=ring[prev], b=ring[(i+1)%ring.length];
    return [p[0]+Math.sign(p[1]-a[1])*distances[prev]+Math.sign(b[1]-p[1])*distances[i],
      p[1]-Math.sign(p[0]-a[0])*distances[prev]-Math.sign(b[0]-p[0])*distances[i]];
  });
  if(!valid(shifted)) return null;
  return shifted.every((p,i)=>{
    const j=(i+1)%ring.length;
    return (shifted[j][0]-p[0])*(ring[j][0]-ring[i][0])+
      (shifted[j][1]-p[1])*(ring[j][1]-ring[i][1])>EPS;
  }) ? shifted : null;
}

export function footprint(plan) {
  const walls=plan.walls.filter(w=>w.exterior);
  if(walls.length<4 || walls.length>256) return null;
  const graph=new Map(), points=new Map();
  const vertex=(x,y)=>{
    const p=[Math.round(x/EPS)*EPS,Math.round(y/EPS)*EPS], key=p.join(",");
    points.set(key,p);
    if(!graph.has(key)) graph.set(key,[]);
    return key;
  };
  for(const w of walls){
    const a=vertex(w.x1,w.y1), b=vertex(w.x2,w.y2);
    if(a===b || (w.x1!==w.x2 && w.y1!==w.y2)) return null;
    graph.get(a).push({end:b,width:w.thickness});
    graph.get(b).push({end:a,width:w.thickness});
  }
  if([...graph.values()].some(edges=>edges.length!==2)) return null;
  const keys=[],seen=new Set();
  let current=graph.keys().next().value, prev;
  while(!seen.has(current)){
    seen.add(current); keys.push(current);
    const edge=graph.get(current).find(e=>e.end!==prev);
    if(!edge) return null;
    prev=current; current=edge.end;
  }
  if(current!==keys[0] || keys.length!==walls.length) return null;
  if(area(keys.map(k=>points.get(k)))<0) keys.reverse();
  const ring=keys.map(k=>points.get(k));
  const widths=keys.map((k,i)=>graph.get(k).find(e=>e.end===keys[(i+1)%keys.length]).width/2);
  for(let i=ring.length-1;i>=0;i--){
    const j=(i+ring.length-1)%ring.length,a=ring[j],p=ring[i],b=ring[(i+1)%ring.length];
    if([0,1].some(k=>a[k]===p[k] && b[k]===p[k])){
      if((p[0]-a[0])*(b[0]-p[0])+(p[1]-a[1])*(b[1]-p[1])<=0) return null;
      // A collinear measured run can have multiple wall thicknesses.
      // The visual roof must still cover the widest exterior face along the run.
      widths[j]=Math.max(widths[j],widths[i]);
      ring.splice(i,1);widths.splice(i,1);
    }
  }
  if(!valid(ring)) return null;
  // Partition each rectangular room at boundary coordinates; corner tests alone miss bays.
  for(const {position:[x,,z],size:[w,,h]} of plan.floors){
    const bounds=[[x-w/2,x+w/2],[-z-h/2,-z+h/2]];
    const [xs,ys]=bounds.map(([lo,hi],k)=>[lo,...new Set(ring.map(p=>p[k]).filter(v=>v>lo+EPS && v<hi-EPS).sort((a,b)=>a-b)),hi]);
    for(let i=1;i<xs.length;i++) for(let j=1;j<ys.length;j++){
      if(!inside(ring,(xs[i]+xs[i-1])/2,(ys[j]+ys[j-1])/2)) return null;
    }
  }
  for(const w of plan.walls.filter(w=>!w.exterior)){
    const dx=w.x2-w.x1,dy=w.y2-w.y1, length=Math.hypot(dx,dy);
    const splits=new Set([0,1]);
    for(const [x,y] of ring){
      for(const t of [dx?(x-w.x1)/dx:0,dy?(y-w.y1)/dy:0]) if(t>0 && t<1) splits.add(t);
    }
    const cuts=[...splits].sort((a,b)=>a-b);
    for(let i=1;i<cuts.length;i++){
      // Rounding the perimeter vertices can leave a sub-tolerance sliver at a shared end.
      if((cuts[i]-cuts[i-1])*length<=EPS) continue;
      const mid=(cuts[i]+cuts[i-1])/2;
      if(!inside(ring,w.x1+mid*dx,w.y1+mid*dy)) return null;
    }
  }
  return offsetRing(ring,widths);
}
