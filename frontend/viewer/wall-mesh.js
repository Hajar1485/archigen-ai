import { BufferGeometry, Float32BufferAttribute } from "three";

// Parement fermé à partir des bandes solides. Aux jonctions de bandes,
// émettre seulement les portions de tableau qui donnent sur un vide.
export function wallMeshGeometry(bands, thickness, inward = 0, finishes, paintIndex=1) {
  const positions = [], d = thickness / 2;
  const left = new Map(), right = new Map();
  for (const band of bands) {
    for (const [map,key] of [[left,band.a],[right,band.b]]) {
      if (!map.has(key)) map.set(key,[]);
      map.get(key).push(band);
    }
  }
  const uv = [], groups = new Map();
  function quad(a,b,c,e,material = 0) {
    if (finishes) {
      const indices = groups.get(material) ?? [];
      const start = positions.length/3;
      for(let i=0;i<6;i++) indices.push(start+i);
      groups.set(material,indices);
    }
    for (const p of [a,b,c,a,c,e]) {
      positions.push(...p);
      if (a[2] === b[2] && b[2] === c[2]) uv.push(p[0], p[1]);
      else if (a[1] === b[1] && b[1] === c[1]) uv.push(p[0], p[2]);
      else uv.push(p[2], p[1]);
    }
  }
  function jamb(x, bottom, top, neighbors, end) {
    function face(lo, hi) {
      if (hi <= lo) return;
      const z = end ? d : -d;
      quad([x,lo,z],[x,lo,-z],[x,hi,-z],[x,hi,z]);
    }
    let cursor = bottom;
    for (const neighbor of neighbors ?? []) {
      if (neighbor.top <= cursor || neighbor.bottom >= top) continue;
      face(cursor,Math.min(neighbor.bottom,top));
      cursor = Math.max(cursor, neighbor.top);
    }
    face(cursor,top);
  }
  function longFace(a,b,bottom,top,side) {
    const z=side*d;
    function draw(start,end,lo,hi,material){
      if(side<0) [start,end]=[end,start];
      quad([start,lo,z],[end,lo,z],[end,hi,z],[start,hi,z],material);
    }
    const sideFinishes=finishes?.get(side);
    if(!sideFinishes?.length) {
      draw(a,b,bottom,top,side===inward && finishes ? paintIndex : 0);
      return;
    }
    const spans=sideFinishes.filter(run=>run.start<b && run.end>a);
    const cuts=[...new Set([a,b,...spans.flatMap(run=>[Math.max(a,run.start),Math.min(b,run.end)])])].sort((u,v)=>u-v);
    for(let i=1;i<cuts.length;i++){
      const start=cuts[i-1],end=cuts[i],mid=(start+end)/2;
      if(end-start<1e-8) continue;
      const finish=spans.find(run=>mid>run.start && mid<run.end);
      const covering=finish?.tileHeight ?? 0;
      if(covering>bottom && covering<top) {
        draw(start,end,bottom,covering,finish.tile);
        draw(start,end,covering,top,paintIndex);
      } else {
        draw(start,end,bottom,top,covering>=top ? finish.tile : finish || side===inward ? paintIndex : 0);
      }
    }
  }

  for (const {a,b,bottom:l,top:h} of bands) {
    longFace(a,b,l,h,1);
    longFace(a,b,l,h,-1);
    quad([a,h,d],[b,h,d],[b,h,-d],[a,h,-d]);
    quad([a,l,-d],[b,l,-d],[b,l,d],[a,l,d]);
    jamb(a,l,h,right.get(a),false);
    jamb(b,l,h,left.get(b),true);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position",new Float32BufferAttribute(positions,3));
  geometry.setAttribute("uv",new Float32BufferAttribute(uv,2));
  geometry.computeVertexNormals();
  if (finishes) {
    const index=[];
    for(const [material,indices] of groups){
      geometry.addGroup(index.length,indices.length,material);
      for(const i of indices) index.push(i);
    }
    geometry.setIndex(index);
  } else if (inward) {
    const outside = [], inside = [];
    const normals = geometry.attributes.normal;
    for(let i=0;i<normals.count;i+=3) {
      const face = normals.getZ(i) === inward ? inside : outside;
      face.push(i,i+1,i+2);
    }
    geometry.setIndex(outside.concat(inside));
    geometry.addGroup(0,outside.length,0);
    geometry.addGroup(outside.length,inside.length,1);
  }
  return geometry;
}
