import * as THREE from "three";
import { facadeDetails } from "./facade.js";
import { styles } from "./styles.js";
import { solidBands } from "./geometry.js";
import { palette, boxFactory } from "./materials.js";
import { buildDetails } from "./details.js";
import { wallMeshGeometry } from "./wall-mesh.js";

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

export function buildModel(plan, cutaway = false, surfaceLibrary, styleId, layout) {
  const root = new THREE.Group();
  const finish = palette(plan.design.materials, surfaceLibrary), box=boxFactory();
  const layers = {};
  for (const key of ["exterior", "interior", "floors"]) {
    layers[key] = new THREE.Group();
    root.add(layers[key]);
  }
  for (const room of plan.floors) {
    const choice=plan.design.floor_finishes?.[room.id];
    const tiled=["bathroom","kitchen"].includes(room.type);
    const color={bathroom:"#c4ccc6",kitchen:"#d0c7b9",corridor:"#c7a987"}[room.type];
    const [x,,z]=room.position,[w,,d]=room.size;
    const material=finish(choice?.material,tiled?"tile":"wood",false,color);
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
      const style=styles[styleId];
      const material = style && wall.exterior ? finish(null,"plaster",false,style.wall)
        : finish(plan.design.wall_finishes?.[wall.id]?.material,wall.exterior?"plaster":"paint");
      const mesh = new THREE.Mesh(wallMeshGeometry(bands,wall.thickness,inward),
        inward ? [material,finish(null,"paint")] : material);
      mesh.position.set(wall.x1,0,-wall.y1);
      mesh.rotation.y = wall.angle;
      mesh.castShadow = mesh.receiveShadow = true;
      mesh.userData = { wallId:wall.id, exterior:wall.exterior, adjacent:wall.adjacent_room_ids };
      group.add(mesh);
    }

  }
  const details=buildDetails(plan,cap,finish,styles[styleId]);
  if(styles[styleId] && layout) facadeDetails(details.parts.exterior,plan,cap,styles[styleId],layout,box,finish);
  root.add(details.root);
  return {root,layers,details};
}
