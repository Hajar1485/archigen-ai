import * as THREE from "three";
import { interiorPalette } from "./interior.js";
import { furnitureParts } from "./furniture-models.js";

const textiles={
  moderne:["#a7acaa","#a76c50"],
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
  const [fabric,accent]=textiles[style] ?? ["#a7a899","#997762"];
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

export function buildFurniture(group,placements,cap,finish,style) {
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
    const bucket=buffers.get(material) ?? {position:[],normal:[],uv:[]};
    buffers.set(material,bucket);
    const x=item.x+item.w/2,z=-item.y-item.h/2, yaw=item.turn*Math.PI/2;
    const a=geometry.attributes, indices=geometry.index;
    const min=new THREE.Vector3(-item.width/2,0,-item.depth/2);
    const max=new THREE.Vector3(item.width/2,item.height,item.depth/2);
    for(let i=0;i<indices.count;i++){
      const index=indices.getX(i);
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
    for(const [name,data] of Object.entries(arrays)){
      geometry.setAttribute(name,new THREE.Float32BufferAttribute(data,name==="uv"?2:3));
    }
    const mesh=new THREE.Mesh(geometry,material);
    mesh.castShadow=!material.transparent;
    mesh.receiveShadow=!material.transparent;
    group.add(mesh);
  }
  for(const value of shapes.values()) value.dispose();
}
