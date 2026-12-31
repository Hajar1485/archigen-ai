import * as THREE from "three";
import { boxFactory, palette } from "./materials.js";
import { siteLayout, overlaps, randomSequence } from "./site-geometry.js";
import { buildPlanting } from "./planting.js";
import { mergeMaterials } from "./mesh-batches.js";

// Cut a rectangular surface into disjoint strips around the opening.
function subtract(r, hole) {
  if (!overlaps(r,hole)) return [r];
  const x=Math.max(r.x,hole.x), y=Math.max(r.y,hole.y);
  const right=Math.min(r.x+r.w,hole.x+hole.w), end=Math.min(r.y+r.h,hole.y+hole.h);
  return [
    {x:r.x,y:r.y,w:x-r.x,h:r.h}, {x:right,y:r.y,w:r.x+r.w-right,h:r.h},
    {x,y:r.y,w:right-x,h:y-r.y}, {x,y:end,w:right-x,h:r.y+r.h-end}
  ].filter(part=>part.w>1e-6 && part.h>1e-6);
}

export function buildEnvironment(plan, surfaceLibrary) {
  const layout=siteLayout(plan), cfg=plan.design.site ?? {};
  const {plot,road,sidewalk,curbs,paths,gardens,vertical,streetClear,elevation:z}=layout;
  const root=new THREE.Group(), context=new THREE.Group(), boundary=new THREE.Group();
  const surfaces=new Map([[root,[]],[context,[]],[boundary,[]]]);
  const box=boxFactory(), mat=palette(plan.design.materials, surfaceLibrary);
  const grass=mat(cfg.terrain_material,"grass"), paving=mat(cfg.paving_material,"paver");
  function surface(r, top, depth, material, group=root) {
    const mesh = box(group,[r.x+r.w/2,top-depth/2,-r.y-r.h/2],[r.w,depth,r.h],material,0,[r.x-plot.x,r.y-plot.y]);
    mesh.castShadow = top > z+.025;
    surfaces.get(group).push(mesh);
    return mesh;
  }
  const fill=(r,holes)=>holes.reduce((parts,h)=>parts.flatMap(p=>subtract(p,h)),[r]);
  const exclusions=[...paths,...gardens];
  // The ground reaches the wall foot. Explicit raised sites leave the house clear.
  if(z>=0) exclusions.push(layout.building);
  if (z < 0) for (const w of plan.walls.filter(w=>w.exterior)) {
    const mid=(w.start+w.end)/2;
    box(root,[w.x1+mid*w.ux,z/2,-w.y1-mid*w.uy],[w.end-w.start,-z,w.thickness],mat(null,"concrete"),w.angle);
  }
  for(const part of fill(plot,exclusions)) surface(part,z,.14,grass);
  const asphalt=mat(cfg.street_material,"asphalt");
  if(streetClear) {
    surface(road,z-.08,.12,asphalt);
    surface(sidewalk,z+.012,.12,paving);
    for(const curb of curbs) surface(curb,z+.018,.15,paving);
    for(const gap of fill(layout.curb,curbs)) surface(gap,z-.03,.12,paving);
    const axis=vertical?"y":"x", size=vertical?"h":"w";
    // Keep the stripe pattern in metres across all three sections of road.
    const samples = new Uint8Array(80 * 4).fill(255);
    for (let i = 0; i < 80; i++) samples[4*i+3] = i >= 20 && i < 48 ? 255 : 0;
    const stripe = new THREE.DataTexture(samples, 1, 80);
    stripe.wrapT = THREE.RepeatWrapping;
    stripe.magFilter = THREE.LinearFilter;
    stripe.minFilter = THREE.LinearMipmapLinearFilter;
    stripe.generateMipmaps = true;
    stripe.needsUpdate = true;
    const paint = new THREE.MeshStandardMaterial({
      map: stripe, color: 0xe2dfd0, roughness: .93, transparent: true, depthWrite: false,
      polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1
    });
    function markRoad(start, length, group) {
      const geometry = new THREE.PlaneGeometry(.09, length);
      const uv = geometry.attributes.uv;
      for (let i = 0; i < uv.count; i++) uv.setY(i, (start + uv.getY(i)*length)/4);
      geometry.rotateX(-Math.PI/2);
      if (!vertical) geometry.rotateY(-Math.PI/2);
      const marking = new THREE.Mesh(geometry, paint);
      const mid = start + length/2;
      marking.position.set(road.x + (vertical ? road.w/2 : mid), z-.08,
        -road.y - (vertical ? mid : road.h/2));
      marking.receiveShadow = true;
      group.add(marking);
    }
    markRoad(0, road[size], root);
    // Continue the streetscape beyond the illustrative parcel in realistic mode.
    const reach=Math.max(plot.w,plot.h,20)*48;
    markRoad(-reach, reach, context);
    markRoad(road[size], reach, context);
    const field={x:plot.x-reach,y:plot.y-reach,w:plot.w+2*reach,h:plot.h+2*reach};
    const strips=[road,sidewalk,layout.curb];
    for(const part of fill(field,[plot,...strips.map(r=>({...r,[axis]:field[axis],[size]:field[size]}))])) surface(part,z,.14,grass,context);
    // A distant tree line gives the street a horizon, outside the displayed site.
    const random=randomSequence(cfg.seed ?? 73);
    const trees=[];
    const depth=vertical ? plot.w : plot.h;
    const farSide=(layout.edge==="south" || layout.edge==="west") ? 1 : -1;
    for(let i=0; i<14; i++) {
      const along=(vertical?plot.y:plot.x)+(Math.floor(i/3)-1)*13+(i%3)*2+random()*3;
      const across=(vertical?plot.x:plot.y)+depth/2+farSide*(depth/2+35+random()*16);
      trees.push({kind:i%4===0?"conifer":"tree", x:vertical?across:along, y:vertical?along:across,
        radius:1.4+random()*.8,height:4.5+random()*3});
    }
    context.add(buildPlanting({plants:trees,gardens:[],objects:[],elevation:z},41,true));
    for(const [i,r] of strips.entries()) for(const start of [r[axis]-reach,r[axis]+r[size]]) {
      surface({...r,[axis]:start,[size]:reach},z+[-.08,.012,.018][i],.14,i===0?asphalt:paving,context);
    }
  }
  for(const [i,path] of paths.entries()) for(const part of fill(path,paths.slice(0,i))) surface(part,z+.012,.14,paving);
  for(const [i,garden] of gardens.entries()) for(const part of fill(garden,gardens.slice(0,i))) surface(part,z,.14,mat(null,"soil"));
  for(const o of layout.objects) {
    surface(o,z+.45,.09,mat(null,"wood"));
    for(const f of [.15,.75]) surface({...o,x:o.x+f*o.w,w:o.w*.1},z+.36,.36,mat(null,"metal"));
  }
  const planting=buildPlanting(layout,cfg.seed ?? 73);
  for (const batch of [...planting.children]) root.add(batch);
  // Low garden walls, excluding access reservations, planting and the house.
  const obstacles=[layout.exclusion,...layout.reservations,...layout.objects,...layout.plants.map(p=>({x:p.x-p.radius,y:p.y-p.radius,w:p.radius*2,h:p.radius*2}))];
  for(const [edge,r] of Object.entries({
    west:{...plot,w:.12},east:{...plot,x:plot.x+plot.w-.12,w:.12},
    north:{x:plot.x+.12,y:plot.y+plot.h-.12,w:plot.w-.24,h:.12},
    south:{x:plot.x+.12,y:plot.y,w:plot.w-.24,h:.12}
  })) if(edge!==layout.edge && r.w>0 && r.h>0) for(const part of fill(r,obstacles)) surface(part,z+.65,.65,mat(null,"plaster"),boundary);
  for(const [group,pieces] of surfaces) mergeMaterials(group,pieces);
  root.add(boundary,context);
  return {root,layout,boundary,context};
}
