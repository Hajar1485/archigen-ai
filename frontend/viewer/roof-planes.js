import {area, EPS, inside} from "./footprint.js";

export const elevation=(plane,p)=>plane[0]*p[0]+plane[1]*p[1]+plane[2];
const difference=(a,b)=>a.map((v,i)=>v-b[i]);

// Clip a convex patch to an affine half-plane, retaining interpolated intersections.
function clip(points,plane) {
  const result=[];
  for(let i=0;i<points.length;i++){
    const p=points[i],q=points[(i+1)%points.length];
    let a=elevation(plane,p), b=elevation(plane,q);
    if(Math.abs(a)<EPS) a=0;
    if(Math.abs(b)<EPS) b=0;
    if(a>=0) result.push(p);
    if(a*b<0){
      const t=a/(a-b);
      result.push([p[0]+t*(q[0]-p[0]),p[1]+t*(q[1]-p[1])]);
    }
  }
  return result.length>=3 && area(result)>EPS*EPS ? result : [];
}

function grid(ring) {
  const [xs,ys]=[0,1].map(k=>[...new Set(ring.map(p=>p[k]))].sort((a,b)=>a-b));
  if((xs.length-1)*(ys.length-1)>400) return null;
  const filled=xs.slice(1).map((x,i)=>ys.slice(1).map((y,j)=>inside(ring,(xs[i]+x)/2,(ys[j]+y)/2)));
  return {xs,ys,filled};
}

// Every maximal inscribed rectangle contributes one tent. Their upper envelope
// yields equal-pitch roofs with valleys through re-entrant corners.
export function roofPlanes(ring,kind,axis="x") {
  const lattice=grid(ring);
  if(!lattice) return null;
  const {xs,ys,filled}=lattice, nx=filled.length, ny=ys.length-1, rectangles=[];
  for(let left=0;left<nx;left++){
    const rows=Array(ny).fill(true);
    for(let right=left;right<nx;right++){
      for(let j=0;j<ny;j++) rows[j] &&= filled[right][j];
      for(let j=0;j<ny;){
        if(!rows[j]) {j++;continue;}
        const bottom=j;
        while(j<ny && rows[j]) j++;
        const top=j;
        const side=(column)=>filled[column]?.slice(bottom,top) ?? [];
        if((left>0 && side(left-1).every(Boolean)) || (right+1<nx && side(right+1).every(Boolean))) continue;
        const horizontal=ring.length===4 ? axis==="x" : xs[right+1]-xs[left]>=ys[top]-ys[bottom];
        const planes=[];
        // A gable can terminate vertically only on a fully exposed end.
        if(kind!=="gable" || !horizontal || side(left-1).some(Boolean)) planes.push([1,0,-xs[left]]);
        if(kind!=="gable" || !horizontal || side(right+1).some(Boolean)) planes.push([-1,0,xs[right+1]]);
        const touches=row=>filled.slice(left,right+1).some(col=>col[row]);
        if(kind!=="gable" || horizontal || touches(bottom-1)) planes.push([0,1,-ys[bottom]]);
        if(kind!=="gable" || horizontal || touches(top)) planes.push([0,-1,ys[top]]);
        rectangles.push({left,right,bottom,top,planes});
      }
    }
  }
  if(rectangles.length>40) return null;
  const result=[];
  for(let i=0;i<nx;i++) for(let j=0;j<ny;j++){
    if(!filled[i][j]) continue;
    const cell=[[xs[i],ys[j]],[xs[i+1],ys[j]],[xs[i+1],ys[j+1]],[xs[i],ys[j+1]]];
    let patches=[{points:cell,plane:[0,0,0]}];
    for(const rect of rectangles){
      if(i<rect.left || i>rect.right || j<rect.bottom || j>=rect.top) continue;
      const next=[];
      for(const old of patches) for(const plane of rect.planes){
        let points=old.points;
        for(const other of rect.planes) if(other!==plane) points=clip(points,difference(other,plane));
        if(!points.length) continue;
        const delta=difference(plane,old.plane);
        if(delta.every(v=>Math.abs(v)<EPS)){next.push({points,plane});continue;}
        const above=clip(points,delta),below=clip(points,delta.map(v=>-v));
        if(above.length) next.push({points:above,plane});
        if(below.length) next.push({points:below,plane:old.plane});
      }
      patches=next;
    }
    result.push(...patches);
    if(result.length>4000) return null;
  }
  return result;
}
