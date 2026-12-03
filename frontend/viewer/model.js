import * as THREE from "three";
import { solidBands } from "./geometry.js";
import { palette, boxFactory } from "./materials.js";
import { buildDetails } from "./details.js";
import { wallMeshGeometry } from "./wall-mesh.js";

function floorMaterial(room) {
  const tiled = ["bathroom", "kitchen"].includes(room.type);
  const color = { bathroom: "#b0c5c4", kitchen: "#d4cbbb", corridor: "#cabda7", bedroom: "#dbbf9f" }[room.type] || "#ddc7a8";
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = color;
  ctx.fillRect(0, 0, 128, 128);
  ctx.strokeStyle = "rgba(71,57,36,0.18)";
  ctx.lineWidth = 1;
  const rows = tiled ? 2 : 5;
  for (let i = 0; i < rows; i++) {
    const y = i * 128 / rows, x = tiled ? 64 : (i * 49) % 128;
    ctx.beginPath();
    ctx.moveTo(0, y); ctx.lineTo(128, y);
    ctx.moveTo(x, y); ctx.lineTo(x, y + 128 / rows);
    ctx.stroke();
  }
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(room.size[0] / 1.35, room.size[2] / 1.35);
  return new THREE.MeshStandardMaterial({ map, roughness: 0.94 });
}

export function disposeTree(root) {
  const geometries = new Set(), materials = new Set(), textures = new Set();
  root.traverse(obj => {
    if (obj.isInstancedMesh) obj.dispose();
    if (obj.geometry) geometries.add(obj.geometry);
    if (obj.material) for (const m of [obj.material].flat()) {
      materials.add(m);
      if (m.map) textures.add(m.map);
    }
  });
  for (const resource of [...textures, ...materials, ...geometries]) resource.dispose();
  root.removeFromParent();
}

export function buildModel(plan, cutaway = false) {
  const root = new THREE.Group();
  const finish = palette(plan.design.materials), box=boxFactory();
  const layers = {};
  for (const key of ["exterior", "interior", "floors"]) {
    layers[key] = new THREE.Group();
    root.add(layers[key]);
  }
  const cube = new THREE.BoxGeometry();
  function addBox(group, spec, material, meta) {
    const mesh = new THREE.Mesh(cube, material);
    mesh.scale.fromArray(spec.size);
    mesh.position.fromArray(spec.position);
    mesh.rotation.y = spec.angle ?? 0;
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.userData = meta;
    group.add(mesh);
    return mesh;
  }
  for (const room of plan.floors) {
    const choice=plan.design.floor_finishes?.[room.id];
    const meta={roomId:room.id,name:room.name,area:room.area};
    if(choice) box(layers.floors,room.position,room.size,finish(choice.material,"wood")).userData=meta;
    else addBox(layers.floors,room,floorMaterial(room),meta);
  }
  // Chaque arbre possède exclusivement ses ressources GPU.
  const cap = cutaway ? Math.min(0.85, plan.height) : plan.height;
  for (const wall of plan.walls) {
    const key = wall.exterior ? "exterior" : "interior";
    const group = layers[key];
    const bands = solidBands(wall.start, wall.end, cap, wall.openings);
    if (bands.length) {
      const mesh = new THREE.Mesh(wallMeshGeometry(bands,wall.thickness),
        finish(plan.design.wall_finishes?.[wall.id]?.material,wall.exterior?"plaster":"concrete"));
      mesh.position.set(wall.x1,0,-wall.y1);
      mesh.rotation.y = wall.angle;
      mesh.castShadow = mesh.receiveShadow = true;
      mesh.userData = { wallId:wall.id, exterior:wall.exterior, adjacent:wall.adjacent_room_ids };
      group.add(mesh);
    }

  }
  const details=buildDetails(plan,cap);
  root.add(details.root);
  return {root,layers,details};
}
