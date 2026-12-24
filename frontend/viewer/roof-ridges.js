import {EPS} from "./footprint.js";
import {elevation} from "./roof-planes.js";

// A level ridge has opposite downhill gradients. Intersect the two lists of
// edge intervals, since a valley may subdivide only one side of a long ridge.
export function levelRidges(patches) {
  const lines=new Map();
  for(const {points,plane} of patches){
    const fixed=plane[0]!==0 ? 0 : 1, along=1-fixed;
    if(!plane[fixed]) continue;
    for(let i=0;i<points.length;i++){
      const a=points[i], b=points[(i+1)%points.length];
      if(Math.abs(a[fixed]-b[fixed])>EPS || Math.abs(a[along]-b[along])<EPS) continue;
      const height=elevation(plane,a);
      if(height<EPS) continue;
      const key=[fixed,Math.round(a[fixed]/EPS),Math.round(height/EPS)].join("/");
      const line=lines.get(key) ?? {fixed,at:a[fixed],height,sides:[[],[]]};
      line.sides[plane[fixed]>0?1:0].push([Math.min(a[along],b[along]),Math.max(a[along],b[along])]);
      lines.set(key,line);
    }
  }
  const ridges=[];
  for(const {fixed,at,height,sides} of lines.values()){
    const intervals=[];
    for(const a of sides[0]) for(const b of sides[1]){
      const start=Math.max(a[0],b[0]),end=Math.min(a[1],b[1]);
      if(end-start>EPS) intervals.push([start,end]);
    }
    intervals.sort((a,b)=>a[0]-b[0]);
    const merged=[];
    for(const [start,end] of intervals){
      const last=merged.at(-1);
      if(last && start<=last[1]+EPS) last[1]=Math.max(last[1],end);
      else merged.push([start,end]);
    }
    for(const [start,end] of merged) if(end-start>.16) ridges.push({fixed,at,height,start,end});
  }
  return ridges;
}
