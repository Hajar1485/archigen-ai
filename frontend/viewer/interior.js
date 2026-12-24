import * as THREE from "three";
import { roomBounds, skirtingRuns } from "./interior-layout.js";

const paint = "#eeeae1";
const palettes = new Map(Object.entries({
  moderne: {paint:"#e3ded4", oak:"#c6a57c", ceramic:"#d5d2c6", trim:"#f3efe5"},
  traditionnel: {paint:"#e8d7bf", oak:"#ae825d", ceramic:"#d6bda2", trim:"#d9c6ac"},
  mediterraneen: {paint:"#f1e4d0", oak:"#cdb18c", ceramic:"#d6d9cd", trim:"#f2e8d9"},
  minimaliste: {paint:"#e8e8e1", oak:"#c6b29a", ceramic:"#d7dbd9", trim:"#f4f3ed"}
}));

export function interiorPalette(style) {
  return palettes.get(style) ?? {paint,oak:"#bf9b72",ceramic:"#d6cdc0",trim:"#f1ece1"};
}

export function floorFinish(room, colors) {
  switch(room.type) {
    case "bathroom": return ["porcelain",colors.ceramic];
    case "kitchen": return ["stoneware",colors.ceramic];
    case "corridor":
    case "entry": return ["stoneware",colors.ceramic];
    default: return ["wood",colors.oak];
  }
}

function buildBatch(group, material, positions, uv, colors, colorSize) {
  if(!positions.length) return;
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions,3));
  if(uv.length) geometry.setAttribute("uv",new THREE.Float32BufferAttribute(uv,2));
  if(colors.length) geometry.setAttribute("color",new THREE.Float32BufferAttribute(colors,colorSize));
  if (!material.isMeshBasicMaterial) geometry.computeVertexNormals();
  const mesh=new THREE.Mesh(geometry,material);
  group.add(mesh);
  return mesh;
}

export function interiorTrim(plan, cap, runs, colors, material) {
  const root=new THREE.Group(), ceiling=new THREE.Group(), layers={};
  const ceilingFaces=[], ceilingUV=[];
  for(const key of ["exterior","interior"]){
    const group=new THREE.Group(), trim=new THREE.Group(), contact=new THREE.Group();
    group.add(trim,contact);
    root.add(group);
    layers[key]={group,trim,contact,base:[],baseUV:[],floor:[],alpha:[]};
  }
  root.add(ceiling);
  const thickness=.014;
  const roomEdges = new Map(plan.floors.map(room=>[room,[]]));
  const boundedRooms = new Set();
  for(const wall of plan.walls){
    for(const [side,sides] of runs.get(wall.id)){
      const nx=side*wall.uy, nz=side*wall.ux;
      const origin=[wall.x1+nx*wall.thickness/2,-wall.y1+nz*wall.thickness/2];
      for(const run of sides) {
        const edges=roomEdges.get(run.room);
        boundedRooms.add(run.room);
        const height=Math.min(cap,run.room.type==="bathroom"?.068:.099);
        for (const [start,end] of skirtingRuns(wall,run,height)) {
          edges.push({
            start,end,origin,nx,nz,height,dx:wall.ux,dz:-wall.uy,
            layer:wall.exterior?"exterior":"interior",
            alongCorner:Math.abs(wall.ux)>Math.abs(wall.uy)
          });
        }
      }
    }
  }
  for(const [room,edges] of roomEdges){
    // Rectangular floor zones may join into an irregular space. Only physical
    // walls contribute skirting or contact shading, including across those joins.
    for(const edge of edges){
      let {start,end}=edge;
      const {origin,nx,nz,dx,dz,height}=edge;
      const {base,baseUV,floor,alpha}=layers[edge.layer];
      const point=(s,d,h)=>[origin[0]+s*dx+d*nx,h,origin[1]+s*dz+d*nz];
      const joins=(s)=>edges.some(other=>other!==edge && Math.abs(dx*other.dx+dz*other.dz)<.1 &&
        [other.start,other.end].some(t=>Math.hypot(point(s,0,0)[0]-other.origin[0]-t*other.dx,
          point(s,0,0)[2]-other.origin[1]-t*other.dz)<.004));
      if(!edge.alongCorner){
        if(joins(start)) start+=thickness;
        if(joins(end)) end-=thickness;
      }
      if(end-start<.023) continue;
      const quad=(d0,h0,d1,h1)=>{
        const points=[point(start,d0,h0),point(end,d0,h0),point(end,d1,h1),point(start,d1,h1)];
        const across=Math.hypot(d1-d0,h1-h0);
        const tex=[[start,0],[end,0],[end,across],[start,across]];
        for(const i of (dx*nz-dz*nx>0 ? [0,1,2,0,2,3] : [0,2,1,0,3,2])){
          base.push(...points[i]);baseUV.push(...tex[i]);
        }
      };
      quad(thickness,0,thickness,height-.005);
      quad(thickness,height-.005,.008,height);
      quad(.008,height,0,height);

      const [minX,minY,maxX,maxY]=roomBounds(room);
      const bounds=[minX,-maxY,maxX,-minY];
      // Restrict the translucent contact strip to the adjacent zone and stop at openings.
      for(const s of [start,end]){
        for(const [d,a] of [[.011,.22],[.14,0]]){
          const p=point(s,d,.001);
          p[0]=Math.max(bounds[0],Math.min(bounds[2],p[0]));
          p[2]=Math.max(bounds[1],Math.min(bounds[3],p[2]));
          floor.push(...p);alpha.push(.22,.19,.16,a);
        }
      }
    }
    if(boundedRooms.has(room) && cap>=plan.height){
      const [x,y,X,Y]=roomBounds(room), height=plan.height-.0015;
      for(const [u,v] of [[x,y],[x,Y],[X,Y],[x,y],[X,Y],[X,y]]){
        ceilingFaces.push(u,height,-v);
        ceilingUV.push(u,v);
      }
    }
  }
  for(const {trim,contact,base,baseUV,floor,alpha} of Object.values(layers)){
    if(base.length){
      const mesh=buildBatch(trim,material(null,"paint",false,colors.trim),base,baseUV,[],0);
      mesh.receiveShadow=true;
    }
    if(floor.length) {
      const mesh=buildBatch(contact,new THREE.MeshBasicMaterial({
        vertexColors:true,transparent:true,depthWrite:false,toneMapped:false,side:THREE.DoubleSide,
        polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1
      }),floor,[],alpha,4);
      const indices=[];
      for(let i=0;i<floor.length/3;i+=4) indices.push(i,i+2,i+1,i+2,i+3,i+1);
      mesh.geometry.setIndex(indices);
    }
  }
  if(ceilingFaces.length){
    const finish=material(null,"plaster",false,"#f2eee6");
    finish.emissive.set(0xf3f0e8);
    finish.emissiveIntensity=.075;
    const mesh=buildBatch(ceiling,finish,ceilingFaces,ceilingUV,[],0);
    mesh.receiveShadow=true;
  }
  return {root,layers,ceiling};
}
