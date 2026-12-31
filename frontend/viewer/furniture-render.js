import * as THREE from "three";
import { interiorPalette } from "./interior.js";
import { furnitureParts } from "./furniture-models.js";
import { livingRugs } from "./furniture-layout.js";

function furnitureContact(group,items) {
  const positions=[], colors=[], triangles=[];
  for(const item of items){
    const x=item.x+item.w/2, z=-item.y-item.h/2, start=positions.length/3;
    positions.push(x,.008,z);
    const alpha=item.kind==="chair"?.10:.24;
    colors.push(.14,.12,.10,alpha);
    for(let i=0;i<12;i++){
      const angle=i*Math.PI/6;
      positions.push(x+Math.cos(angle)*(item.w/2),.008,z-Math.sin(angle)*(item.h/2));
      colors.push(.14,.12,.10,0);
      triangles.push(start,start+i+1,start+(i+1)%12+1);
    }
  }
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute("position",new THREE.Float32BufferAttribute(positions,3));
  geometry.setAttribute("color",new THREE.Float32BufferAttribute(colors,4));
  geometry.setIndex(triangles);
  const material=new THREE.MeshBasicMaterial({vertexColors:true,transparent:true,depthWrite:false,toneMapped:false});
  const mesh=new THREE.Mesh(geometry,material);
  group.add(mesh);
  return mesh;
}

function rugsMesh(group,rugs,finish) {
  if(!rugs.length) return;
  const positions=[], uv=[], colors=[];
  const field=new THREE.Color("#a99c87"), border=new THREE.Color("#766d5d");
  function patch(left,front,right,back,color){
    for(const [x,y] of [[left,front],[right,front],[right,back],[left,front],[right,back],[left,back]]){
      positions.push(x,.006,-y);uv.push(x,y);colors.push(color.r,color.g,color.b);
    }
  }
  for(const {x,y,w,h} of rugs){
    const t=.027;
    patch(x,y,x+w,y+t,border);
    patch(x,y+h-t,x+w,y+h,border);
    patch(x,y+t,x+t,y+h-t,border);
    patch(x+w-t,y+t,x+w,y+h-t,border);
    patch(x+t,y+t,x+w-t,y+h-t,field);
  }
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute("position",new THREE.Float32BufferAttribute(positions,3));
  geometry.setAttribute("uv",new THREE.Float32BufferAttribute(uv,2));
  geometry.setAttribute("color",new THREE.Float32BufferAttribute(colors,3));
  geometry.computeVertexNormals();
  const material=finish(null,"plaster").clone();
  material.color.set(0xffffff);
  material.vertexColors=true;
  material.roughness=1;
  const mesh=new THREE.Mesh(geometry,material);
  mesh.receiveShadow=true;
  group.add(mesh);
}

const textiles={
  moderne:["#929f9c","#ad7153"],
  traditionnel:["#cec0a7","#8f6758"],
  mediterraneen:["#d8cbbb","#7e9284"],
  minimaliste:["#adada3","#636a69"]
};

function roundedBox(w,h,d,r) {
  const radius=Math.min(r,w/3,h/3,d/3);
  const bevel=r>=.018;
  const shape=bevel ? new THREE.BoxGeometry(1,1,1,3,3,3) : new THREE.BoxGeometry(w,h,d);
  const {position,normal,uv}=shape.attributes;
  const half=[w/2,h/2,d/2], inner=half.map(value=>value-radius);
  const vertex=new THREE.Vector3(), unit=new THREE.Vector3(), edge=new THREE.Vector3();
  for(let i=0;i<position.count;i++){
    const face=unit.fromBufferAttribute(normal,i);
    const u=Math.abs(face.x)>.5?d:w, v=Math.abs(face.y)>.5?d:h;
    uv.setXY(i,uv.getX(i)*u,uv.getY(i)*v);
    if(!bevel) continue;
    vertex.fromBufferAttribute(position,i);
    edge.set(0,0,0);
    for(let k=0;k<3;k++){
      const raw=vertex.getComponent(k), sign=Math.sign(raw);
      vertex.setComponent(k,sign*inner[k]);
      if(Math.abs(raw)>.4) edge.setComponent(k,sign);
    }
    edge.normalize();
    vertex.addScaledVector(edge,radius);
    position.setXYZ(i,vertex.x,vertex.y,vertex.z);
    normal.setXYZ(i,edge.x,edge.y,edge.z);
  }
  return shape;
}

function materials(finish,style) {
  const color=interiorPalette(style);
  const [fabric,accent]=textiles[style] ?? ["#919b92","#a86d52"];
  return {
    wood:finish(null,"wood",false,color.oak),
    fabric:finish(null,"plaster",false,fabric),
    accent:finish(null,"paint",false,accent),
    linen:finish(null,"plaster",false,"#e4d8c7"),
    ivory:finish(null,"paint",false,"#f3ede1"),
    hardware:finish(null,"metal",false,"#8a8d8b"),
    shadow:finish(null,"paint",false,"#4f493e"),
    black:finish(null,"metal",false,"#333437"),
    screen:finish(null,"metal",false,"#313b42"),
    stone:finish(null,"limestone",false,"#d3c9b4"),
    porcelain:finish(null,"porcelainSurface",false,"#f1eee6"),
    basin:finish(null,"porcelainSurface",false,"#bbbeb8"),
    glass:finish(null,"glass",true,"#d6edec")
  };
}

export function buildFurniture(group,placements,cap,finish,style,plan) {
  const visible=placements.filter(item=>item.height<=cap);
  if(!visible.length) return;
  const base=materials(finish,style), shapes=new Map();
  const batches=new Map(), glass=[];
  const vector=new THREE.Vector3(), normal=new THREE.Vector3();
  const rotation=new THREE.Vector3(0,1,0), axisZ=new THREE.Vector3(0,0,1);
  function shape(key,create){
    if(!shapes.has(key)) shapes.set(key,create());
    return shapes.get(key);
  }
  function add(geometry,material,at,scale,tilt,item,transparent){
    const buffers=material.transparent ? transparent : batches;
    const bucket=buffers.get(material) ?? {position:[],normal:[],uv:[],index:[]};
    buffers.set(material,bucket);
    const x=item.x+item.w/2,z=-item.y-item.h/2, yaw=item.turn*Math.PI/2;
    const a=geometry.attributes, indices=geometry.index;
    const min=new THREE.Vector3(-item.width/2,0,-item.depth/2);
    const max=new THREE.Vector3(item.width/2,item.height,item.depth/2);
    const offset=bucket.position.length/3;
    for(let index=0;index<a.position.count;index++){
      vector.fromBufferAttribute(a.position,index).multiply(scale);
      if(tilt) vector.applyAxisAngle(axisZ,tilt);
      vector.add(at);
      // Keep every component inside its allocated volume, including authored sizes.
      vector.clamp(min,max);
      vector.applyAxisAngle(rotation,yaw);
      bucket.position.push(vector.x+x,vector.y,vector.z+z);
      normal.fromBufferAttribute(a.normal,index);
      normal.set(normal.x/scale.x,normal.y/scale.y,normal.z/scale.z).normalize();
      if(tilt) normal.applyAxisAngle(axisZ,tilt);
      normal.applyAxisAngle(rotation,yaw);
      bucket.normal.push(normal.x,normal.y,normal.z);
      bucket.uv.push(a.uv.getX(index),a.uv.getY(index));
    }
    for(let i=0;i<indices.count;i++) bucket.index.push(offset+indices.getX(i));
  }
  for(const item of visible){
    const localGlass=new Map(), unit=new THREE.Vector3(1,1,1);
    const finishSet=item.material?{...base,wood:finish(item.material,"wood")}:base;
    const place=(geometry,material,x,y,z,scale=unit,tilt=0)=>
      add(geometry,material,new THREE.Vector3(x,y,z),scale,tilt,item,localGlass);
    furnitureParts(item,{
      box(x,y,z,w,h,d,mat,radius=.016,tilt=0){
        if(Math.min(w,h,d)<=0) return;
        const key=[w,h,d,radius].map(v=>Math.round(v*1e6)).join("/");
        place(shape(key,()=>roundedBox(w,h,d,radius)),mat,x,y,z,unit,tilt);
      },
      sphere(x,y,z,rx,ry,rz,mat){
        place(shape("sphere",()=>new THREE.SphereGeometry(1,12,8)),mat,x,y,z,new THREE.Vector3(rx,ry,rz));
      },
      cylinder(x,y,z,r,height,mat){
        place(shape("cylinder",()=>new THREE.CylinderGeometry(1,1,1,12)),mat,x,y,z,new THREE.Vector3(r,height,r));
      }
    },finishSet);
    for(const batch of localGlass) glass.push(batch);
  }
  for(const [material,arrays] of [...batches,...glass]){
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute("position",new THREE.Float32BufferAttribute(arrays.position,3));
    geometry.setAttribute("normal",new THREE.Float32BufferAttribute(arrays.normal,3));
    geometry.setAttribute("uv",new THREE.Float32BufferAttribute(arrays.uv,2));
    geometry.setIndex(arrays.index);
    const mesh=new THREE.Mesh(geometry,material);
    mesh.castShadow=!material.transparent;
    mesh.receiveShadow=!material.transparent;
    group.add(mesh);
  }
  for(const value of shapes.values()) value.dispose();
  if(plan) rugsMesh(group,livingRugs(plan,visible,cap),finish);
  return furnitureContact(group,visible);
}
