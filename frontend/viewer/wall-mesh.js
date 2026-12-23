import { BufferGeometry, Float32BufferAttribute } from "three";

// Parement fermé à partir des bandes solides. Aux jonctions de bandes,
// émettre seulement les portions de tableau qui donnent sur un vide.
export function wallMeshGeometry(bands, thickness, inward = 0) {
  const positions = [], d = thickness / 2;
  const left = new Map(), right = new Map();
  for (const band of bands) {
    for (const [map,key] of [[left,band.a],[right,band.b]]) {
      if (!map.has(key)) map.set(key,[]);
      map.get(key).push(band);
    }
  }
  const uv = [];
  function quad(a,b,c,e) {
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
  for (const {a,b,bottom:l,top:h} of bands) {
    quad([a,l,d],[b,l,d],[b,h,d],[a,h,d]);
    quad([b,l,-d],[a,l,-d],[a,h,-d],[b,h,-d]);
    quad([a,h,d],[b,h,d],[b,h,-d],[a,h,-d]);
    quad([a,l,-d],[b,l,-d],[b,l,d],[a,l,d]);
    jamb(a,l,h,right.get(a),false);
    jamb(b,l,h,left.get(b),true);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position",new Float32BufferAttribute(positions,3));
  geometry.setAttribute("uv",new Float32BufferAttribute(uv,2));
  geometry.computeVertexNormals();
  if (inward) {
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
