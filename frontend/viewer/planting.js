import * as THREE from "three";
import { randomSequence } from "./site-geometry.js";

// A folded leaf has two lit faces. Reuse one small spray throughout the canopy.
function leafSpray(random, leafCount) {
  const vertices = [], colors = [];
  for (let i=0;i<leafCount;i++) {
    const y=2*random()-1, a=random()*2*Math.PI, r=Math.sqrt(1-y*y)*random()**.28;
    const origin=new THREE.Vector3(r*Math.cos(a)*.81,y*.81,r*Math.sin(a)*.81);
    const tip=new THREE.Vector3(Math.cos(a)*.252,.16*(random()-.5),Math.sin(a)*.252);
    const side=new THREE.Vector3(-Math.sin(a)*.113,.07,Math.cos(a)*.113);
    const end=origin.clone().addScaledVector(tip,2);
    const mid=origin.clone().add(tip);
    const left=mid.clone().add(side),right=mid.clone().sub(side);
    mid.y+=.05;
    const shade=.64+.35*random();
    for(const v of [origin,left,mid,mid,left,end,origin,mid,right,mid,end,right]) {
      vertices.push(v.x,v.y,v.z);
      colors.push(shade,shade,shade*.94);
    }
  }
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute("position",new THREE.Float32BufferAttribute(vertices,3));
  geometry.setAttribute("color",new THREE.Float32BufferAttribute(colors,3));
  geometry.computeVertexNormals();
  return geometry;
}

// All offsets are fractions of the reserved crown radius and plan height.
export function buildPlanting(layout, seed, distant = false) {
  const root = new THREE.Group();
  const random = randomSequence(seed);
  const {plants, gardens, objects, elevation} = layout;
  const timber = [], foliage = [], needles = [], grasses = [];
  const up = new THREE.Vector3(0, 1, 0);
  const pose = new THREE.Object3D();
  function instance(list, color) {
    pose.updateMatrix();
    list.push([pose.matrix.clone(), new THREE.Color(color).offsetHSL(0, 0, (random() - .5) * .065)]);
  }
  function branch(from, to, radius) {
    const axis = to.clone().sub(from);
    pose.position.copy(from).lerp(to, .5);
    pose.scale.set(radius, axis.length(), radius);
    pose.quaternion.setFromUnitVectors(up, axis.normalize());
    instance(timber, 0x715849);
  }
  for (const p of plants) {
    const point = (x, y, z) => new THREE.Vector3(p.x + x*p.radius, elevation + y*p.height, -p.y + z*p.radius);
    const conifer = p.kind === "conifer", shrub = p.kind === "shrub";
    const twist = random()*Math.PI*2, fullness = .82+random()*.18;
    const lean = .15*(random()-.5), color = random();
    if (!shrub) branch(point(0,0,0), point(lean,.76,0), p.radius*.075);
    if (conifer) {
      const levels=distant?8:12, shoots=distant?5:7;
      for (let level=0; level<levels; level++) {
        const t=level/(levels-1), taper=1-t*.84;
        for (let i=0; i<shoots; i++) {
          const a=twist+(i+level*.41)*Math.PI*2/shoots+(random()-.5)*.54;
          const outer=taper*(.27+random()*.20)*fullness;
          pose.position.copy(point(outer*Math.cos(a)+lean*t,.23+t*.72+(random()-.5)*.052,outer*Math.sin(a)));
          pose.rotation.set(.24*(random()-.5),-a,-.15-.47*random());
          pose.scale.set(.53*p.radius*taper,(distant?.12:.102)*p.height*taper,.30*p.radius*taper);
          instance(needles, color<.4 ? (t<.45?0x3e6044:0x577450) : (t<.45?0x526544:0x697d51));
        }
      }
      continue;
    }
    const base = shrub ? .08 : .32+random()*.15;
    const count = distant ? 19 : shrub ? 22 : 46;
    const leafTone = shrub ? (color<.45?0x778048:0x5d703c) : (color<.38?0x647842:0x4f703a);
    for (let i=0; i<count; i++) {
      const t=(i+.5)/count, a=twist+i*2.39996+random()*.6;
      const lobe = .91+.13*Math.sin(a*3+t*8);
      const radial=Math.sqrt(1-(2*t-1)**2)*(.48+.18*random())*lobe*fullness;
      const x=radial*Math.cos(a)+lean*t, z=radial*Math.sin(a);
      pose.position.copy(point(x,base+t*(.90-base)+.035*(random()-.5),z));
      pose.rotation.set(.25*random(),a,.32*random());
      pose.scale.set(p.radius*(.255+.096*random()),p.height*(shrub?.115:.086),p.radius*.275);
      instance(foliage, leafTone);
      if (!shrub && i%9===2) branch(point(0,.28+.20*t,0),pose.position.clone(),p.radius*.031);
    }
  }
  // Small drifts of ornamental grass break up bare soil between specimen plants.
  for (const bed of gardens) {
    const radius = .19;
    if (bed.w<2*radius || bed.h<2*radius) continue;
    for (let i=0; i<Math.min(95,bed.w*bed.h*2); i++) {
      const x=bed.x+radius+random()*(bed.w-2*radius);
      const y=bed.y+radius+random()*(bed.h-2*radius);
      if (objects.some(r=>x+radius>r.x && x-radius<r.x+r.w && y+radius>r.y && y-radius<r.y+r.h)) continue;
      pose.position.set(x,elevation,-y);
      pose.rotation.set(0,random()*Math.PI,0);
      pose.scale.set(radius,.24+random()*.22,radius);
      instance(grasses,i%5 ? 0x8b9459 : 0xab995e);
    }
  }
  function batch(geometry, items) {
    if (!items.length) { geometry.dispose(); return; }
    const material = new THREE.MeshStandardMaterial({ roughness:.93, vertexColors:!!geometry.attributes.color, side:geometry.attributes.color?THREE.DoubleSide:THREE.FrontSide });
    const mesh = new THREE.InstancedMesh(geometry,material,items.length);
    items.forEach(([matrix,color], i)=>{mesh.setMatrixAt(i,matrix);mesh.setColorAt(i,color);});
    mesh.castShadow = !distant;
    mesh.receiveShadow = !distant;
    root.add(mesh);
  }
  batch(new THREE.CylinderGeometry(.55,1,1,7), timber);
  batch(leafSpray(random, distant ? 11 : 28),foliage);
  batch(new THREE.ConeGeometry(1,1,7),needles);
  const blades=[];
  for(let i=0;i<20;i++) {
    const a=i*2.4, x=Math.cos(a), z=Math.sin(a), h=.45+.5*random();
    blades.push(.08*x,0,.08*z, .35*x-.09*z,h*.65,.35*z+.09*x, .9*x,h,.9*z);
  }
  const tuft=new THREE.BufferGeometry();
  tuft.setAttribute('position',new THREE.Float32BufferAttribute(blades,3));
  tuft.computeVertexNormals();
  batch(tuft,grasses);
  return root;
}
