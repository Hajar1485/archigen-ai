import * as THREE from "three";
import { facadeDetails } from "./facade.js";
import { styles } from "./styles.js";
import { solidBands } from "./geometry.js";
import { palette, boxFactory } from "./materials.js";
import { buildDetails } from "./details.js";
import { wallMeshGeometry } from "./wall-mesh.js";
import { daylightRatio, finishRuns } from "./interior-layout.js";
import { buildFurniture } from "./furniture-render.js";
import { interiorPalette, floorFinish, interiorTrim } from "./interior.js";

export function disposeTree(root) {
  const geometries = new Set(), materials = new Set(), textures = new Set();
  root.traverse(obj => {
    if (obj.isInstancedMesh) obj.dispose();
    if (obj.geometry) geometries.add(obj.geometry);
    if (obj.material) for (const m of [obj.material].flat()) {
      materials.add(m);
      for (const map of [m.map,m.normalMap,m.roughnessMap,m.bumpMap]) {
        if (map && !map.userData.sharedSurface) textures.add(map);
      }
    }
  });
  for (const resource of [...textures, ...materials, ...geometries]) resource.dispose();
  root.removeFromParent();
}

export function buildModel(plan, cutaway = false, surfaceLibrary, styleId, layout, furniture = []) {
  const root = new THREE.Group();
  const finish = palette(plan.design.materials, surfaceLibrary), box=boxFactory();
  const layers = {};
  const style=styles[styleId], colors=interiorPalette(styleId), runs=finishRuns(plan);
  for (const key of ["exterior", "interior", "floors"]) {
    layers[key] = new THREE.Group();
    root.add(layers[key]);
  }
  for (const room of plan.floors) {
    const choice=plan.design.floor_finishes?.[room.id];
    const [kind,color]=floorFinish(room,colors);
    const [x,,z]=room.position,[w,,d]=room.size;
    const material=finish(choice?.material,kind,false,color);
    box(layers.floors,room.position,room.size,material,0,[x-w/2,-z-d/2]).userData={
      roomId:room.id,name:room.name,area:room.area
    };
  }
  const cap = cutaway ? Math.min(0.85, plan.height) : plan.height;
  for (const wall of plan.walls) {
    const key = wall.exterior ? "exterior" : "interior";
    const group = layers[key];
    const bands = solidBands(wall.start, wall.end, cap, wall.openings);
    if (bands.length) {

      const room = wall.exterior && plan.floors.find(r=>wall.adjacent_room_ids?.includes(r.id));
      const inward = room ? Math.sign((room.position[0]-wall.x1)*wall.uy + (room.position[2]+wall.y1)*wall.ux) : 0;
      const explicit=plan.design.wall_finishes?.[wall.id]?.material;
      const painted=finish(wall.exterior?null:explicit,"paint",false,colors.paint);
      const material = wall.exterior ? (style ? finish(null,"plaster",false,style.wall)
        : finish(explicit,"plaster")) : painted;
      const finishes=new Map([...runs.get(wall.id)].map(([side,spans])=>[side,spans.map(run=>{
        const type=run.room.type;
        const tileHeight=type==="bathroom"?Math.min(2.1,plan.height*.78):type==="kitchen"?1.18:0;
        return {...run,tileHeight,tile:type==="bathroom"?2:3};
      })]));
      const materials=[material,painted,
        finish(null,"walltile",false,"#d6dfda"),finish(null,"walltile",false,colors.ceramic)];
      const mesh = new THREE.Mesh(wallMeshGeometry(bands,wall.thickness,inward,finishes,painted===material ? 0 : 1),materials);
      mesh.position.set(wall.x1,0,-wall.y1);
      mesh.rotation.y = wall.angle;
      mesh.castShadow = mesh.receiveShadow = true;
      mesh.userData = { wallId:wall.id, exterior:wall.exterior, adjacent:wall.adjacent_room_ids };
      group.add(mesh);
    }

  }
  const details=buildDetails(plan,cap,finish,styles[styleId]);
  if(styles[styleId] && layout) facadeDetails(details.parts.exterior,plan,cap,styles[styleId],layout,box,finish);
  const interior=interiorTrim(plan,cap,runs,colors,finish);
  const furnitureContact=buildFurniture(details.parts.furniture,furniture,cap,finish,styleId,plan);
  root.add(details.root,interior.root,details.parts.furniture);
  const daylight=new Map(plan.floors.map(room=>[room.id,daylightRatio(plan,room,runs)]));
  return {root,layers,details,interior,daylight,furnitureContact};
}
