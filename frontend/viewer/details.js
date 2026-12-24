import * as THREE from "three";
import { boxOnWall, solidBands } from "./geometry.js";
import { boxFactory, palette } from "./materials.js";
import { overlaps } from "./site-geometry.js";

// Batch each bay by material while preserving its opening metadata for highlights.
function mergeJoinery(group, pieces) {
  const materials=new Map();
  for(const mesh of pieces){
    const batch=materials.get(mesh.material) ?? [];
    batch.push(mesh);materials.set(mesh.material,batch);
  }
  for(const [material,parts] of materials){
    if(parts.length<2) continue;
    const origin=parts[0].position.clone(), positions=[], normals=[], uvs=[];
    for(const part of parts){
      const {position,normal,uv}=part.geometry.attributes;
      const vector=new THREE.Vector3(), up=new THREE.Vector3(0,1,0);
      const offset=part.position.clone().sub(origin);
      const indices=part.geometry.index;
      for(let i=0;i<indices.count;i++){
        const index=indices.getX(i);
        vector.fromBufferAttribute(position,index).applyAxisAngle(up,part.rotation.y).add(offset);
        positions.push(vector.x,vector.y,vector.z);
        vector.fromBufferAttribute(normal,index).applyAxisAngle(up,part.rotation.y);
        normals.push(vector.x,vector.y,vector.z);
        uvs.push(uv.getX(index),uv.getY(index));
      }
      part.removeFromParent();
    }
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute("position",new THREE.Float32BufferAttribute(positions,3));
    geometry.setAttribute("normal",new THREE.Float32BufferAttribute(normals,3));
    geometry.setAttribute("uv",new THREE.Float32BufferAttribute(uvs,2));
    const mesh=new THREE.Mesh(geometry,material);
    mesh.position.copy(origin);
    mesh.castShadow=parts[0].castShadow;
    mesh.receiveShadow=true;
    mesh.userData=parts[0].userData;
    group.add(mesh);
  }
}

export function buildDetails(plan, cap, mat = palette(plan.design.materials), style) {
  const root = new THREE.Group(),
    parts = {},
    box = boxFactory();
  for (const k of ["exterior", "interior", "furniture"]) {
    parts[k] = new THREE.Group();
    root.add(parts[k]);
  }
  // A shallow base finish follows only outward faces with an identifiable room side.
  for (const w of plan.walls.filter(w=>w.exterior)) {
    const room = plan.floors.find(r=>w.adjacent_room_ids?.includes(r.id));
    if (!room) continue;
    const outward = Math.sign((w.x1-room.position[0])*w.uy + (-w.y1-room.position[2])*w.ux);
    if (!outward) continue;
    for (const band of solidBands(w.start,w.end,Math.min(style?.baseHeight ?? .20,cap),w.openings)) {
      const s = boxOnWall(w,band.a,band.b,band.bottom,band.top,.018);
      const offset = outward*(w.thickness/2+.009);
      s.position[0] += offset*w.uy;
      s.position[2] += offset*w.ux;
      box(parts.exterior,s.position,s.size,mat(null,style ? "limestone" : "concrete",false,style?.baseColor),s.angle).userData={wallId:w.id};
    }
  }
  const obstacles = [];
  for (const w of plan.walls)
    for (const o of w.openings) {
      const isDoor = o.kind === "door",
        a = o.offset,
        b = a + o.width,
        low = o.sill,
        high = low + o.height;
      if (o.kind !== "window") {
        const mid = boxOnWall(w, a, b, 0, 1, 1.5).position;
        obstacles.push({
          x: mid[0] - (Math.abs(w.ux) * o.width + Math.abs(w.uy) * 1.5) / 2,
          y: -mid[2] - (Math.abs(w.uy) * o.width + Math.abs(w.ux) * 1.5) / 2,
          w: Math.abs(w.ux) * o.width + Math.abs(w.uy) * 1.5,
          h: Math.abs(w.uy) * o.width + Math.abs(w.ux) * 1.5
        });
      }
      if (low >= cap) continue;
      const spec = (isDoor ? plan.design.doors : plan.design.windows)?.[o.id] ?? {};
      const trim = Math.min(spec.frame_width ?? .045,o.width/5,o.height/5);
      const depth = Math.min(spec.frame_depth ?? 0.07, w.thickness);
      const group = parts[w.exterior ? "exterior" : "interior"], pieces = [];
      function piece(start, end, lo, hi, d, material, shift = 0) {
        hi = Math.min(cap, hi);
        if (hi <= lo || end <= start) return;
        const s = boxOnWall(w, start, end, lo, hi, d);
        s.position[0] += shift * w.uy;
        s.position[2] += shift * w.ux;
        const m = box(group, s.position, s.size, material, s.angle);
        m.userData = { openingId: o.id, wallId: w.id };
        pieces.push(m);
        return m;
      }
      if (o.kind !== "window" && low === 0) {
        piece(a,b,-.022,.0008,w.thickness,mat(null,"limestone",false,"#b4aa96"));
      }
      if (o.kind === "opening") {
        const lining=mat(null,"paint",false,"#e5dfd4");
        const edge=Math.min(.014,trim*.5);
        piece(a,a+edge,low,high,w.thickness,lining);
        piece(b-edge,b,low,high,w.thickness,lining);
        piece(a+edge,b-edge,high-edge,high,w.thickness,lining);
        mergeJoinery(group,pieces);
        continue;
      }
      const doorFrameColor=w.exterior ? undefined : style?.trim==="veneer" ? "#b49a79" : "#e4dbcd";
      const frame = mat(spec.frame_material,isDoor?"veneer":"metal",false,isDoor?doorFrameColor:"#464a49");
      piece(a, a + trim, low, high, depth, frame);
      piece(b - trim, b, low, high, depth, frame);
      piece(a + trim, b - trim, high - trim, high, depth, frame);
      if (isDoor) {
        const thickness = Math.min(spec.leaf_thickness ?? 0.04, w.thickness);
        const leafColor=w.exterior ? undefined : style?.trim==="veneer" ? "#b28760" : "#c4a984";
        piece(a+trim,b-trim,low+.008,high-trim,thickness,mat(spec.leaf_material,"veneer",false,leafColor));
        const lining=Math.min(.017,trim*.42);
        const liningDepth=Math.max(0,(w.thickness-depth)/2);
        for(const side of [-1,1]) if(liningDepth>.007){
          const shift=side*(depth+liningDepth)/2;
          piece(a,a+lining,low,high,liningDepth,frame,shift);
          piece(b-lining,b,low,high,liningDepth,frame,shift);
          piece(a+lining,b-lining,high-lining,high,liningDepth,frame,shift);
        }
        if (w.exterior && !spec.leaf_material) {
          for (const side of [-1,1]) for (const fraction of [.25,.5,.75]) {
            const at=low+o.height*fraction;
            piece(a+trim,b-trim,at,at+.006,.002,mat(null,"metal"),side*(thickness/2+.001));
          }
        }
        const openWidth=o.width-2*trim;
        if(openWidth<.18 || o.height<.5){mergeJoinery(group,pieces); continue;}
        const rose=Math.min(.049,openWidth*.20,o.height*.18);
        const inset=Math.min(.075,openWidth*.27);
        const slides=spec.operation==="sliding";
        const fromEnd=spec.hinge==="end";
        const latch=fromEnd?a+trim+inset:b-trim-inset;
        const h=low+Math.min(1.01,o.height*.54);
        const metal=mat(null,"metal",false,"#8b8a82");
        for(const side of [-1,1]){
          const surface=thickness/2, projection=Math.min(.043,openWidth*.15);
          piece(latch-rose/2,latch+rose/2,h-rose/2,h+rose/2,.009,metal,side*(surface+.0045));
          if(slides || h+.011>=cap) continue;
          piece(latch-.011,latch+.011,h-.010,h+.010,projection,metal,side*(surface+.006+projection/2));
          const tip=latch+(fromEnd?1:-1)*Math.min(.109,openWidth*.37);
          piece(Math.min(latch,tip)-.010,Math.max(latch,tip)+.010,h-.010,h+.010,.021,metal,
            side*(surface+.006+projection));
        }
      } else {
        const sillHeight=Math.min(.025,trim*.62);
        const sill=mat(null,"limestone",false,"#c0b7a7");
        piece(a+trim,b-trim,low,low+sillHeight,w.exterior?w.thickness+.045:depth,sill);
        piece(a+trim,b-trim,low+sillHeight,low+trim,depth,frame);
        const glass = piece(
          a + trim,
          b - trim,
          low + trim,
          high - trim,
          0.008,
          mat(spec.glazing_material, "glass", true)
        );
        if (glass) glass.castShadow = false;
        for (let i = 1; i < (spec.columns ?? 1); i++) {
          const at = a + (o.width * i) / spec.columns;
          piece(at - trim / 2, at + trim / 2, low + trim, high - trim, depth, frame);
        }
        for (let i = 1; i < (spec.rows ?? 1); i++) {
          const at = low + (o.height * i) / spec.rows;
          piece(a + trim, b - trim, at - trim / 2, at + trim / 2, depth, frame);
        }
      }
      mergeJoinery(group,pieces);
    }
  for (const f of plan.design.furniture ?? []) {
    if (f.height > cap || obstacles.some((o) => overlaps(o, f))) continue;
    obstacles.push(f);
    const x = f.x + f.w / 2,
      z = -f.y - f.h / 2,
      h = f.height,
      wood = mat(f.material, "wood");
    const place = (cx, cy, cz, w, height, d, m) =>
      box(parts.furniture, [cx, cy, cz], [w, height, d], m);
    if (f.kind === "table") {
      place(x, h * 0.92, z, f.w, h * 0.16, f.h, wood);
      for (const dx of [-0.38, 0.38])
        for (const dz of [-0.38, 0.38])
          place(x + dx * f.w, h * 0.42, z + dz * f.h, f.w * 0.08, h * 0.84, f.h * 0.08, wood);
    } else if (f.kind === "sofa") {
      const cloth = mat(f.material, "plaster");
      place(x, h * 0.27, z, f.w, h * 0.54, f.h, cloth);
      place(x, h * 0.74, z - f.h * 0.42, f.w, h * 0.52, f.h * 0.16, cloth);
      for (const end of [-1, 1])
        place(x + end * f.w * 0.455, h * 0.59, z, f.w * 0.09, h * 0.36, f.h, cloth);
    } else {
      place(x, h * 0.22, z, f.w, h * 0.44, f.h, wood);
      place(x, h * 0.62, z, f.w * 0.96, h * 0.34, f.h * 0.96, mat(null, "plaster"));
      place(x, h * 0.88, z - f.h * 0.31, f.w * 0.8, h * 0.24, f.h * 0.27, mat(null, "tile"));
    }
  }
  return { root, parts };
}
