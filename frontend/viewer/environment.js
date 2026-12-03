import * as THREE from "three";
import { boxFactory, palette } from "./materials.js";
import { siteLayout } from "./site-geometry.js";

export function buildEnvironment(plan) {
  const layout = siteLayout(plan),
    cfg = plan.design.site ?? {};
  const root = new THREE.Group(),
    box = boxFactory(),
    mat = palette(plan.design.materials);
  const z = layout.elevation;
  function surface(r, top, depth, material) {
    return box(root, [r.x + r.w / 2, top - depth / 2, -r.y - r.h / 2], [r.w, depth, r.h], material);
  }
  surface(layout.plot, z, 0.14, mat(cfg.terrain_material, "grass"));
  if (layout.streetClear) {
    surface(layout.road, z - 0.08, 0.08, mat(cfg.street_material, "asphalt"));
    surface(layout.sidewalk, z + 0.012, 0.12, mat(cfg.paving_material, "concrete"));
    for (const curb of layout.curbs) surface(curb, z + 0.018, 0.15, mat(null, "concrete"));
  }
  for (const path of layout.paths)
    surface(
      path,
      z + 0.014,
      0.035,
      mat(cfg.paving_material, cfg.access_kind === "driveway" ? "concrete" : "tile")
    );
  for (const garden of layout.gardens) {
    // Terre végétale et bordure basse rendent lisibles les plates-bandes.
    surface(garden, z + 0.025, 0.035, mat(null, "wood"));
    if (garden.w > 0.12 && garden.h > 0.12)
      surface(
        { ...garden, x: garden.x + 0.05, y: garden.y + 0.05, w: garden.w - 0.1, h: garden.h - 0.1 },
        z + 0.03,
        0.022,
        mat(null, "soil")
      );
  }
  const road = layout.road;
  const stripe =
    layout.streetClear && (layout.vertical ? road.h : road.w) > 2.4
      ? new THREE.MeshStandardMaterial({ color: 0xe5deba })
      : null;
  const length = layout.vertical ? road.h : road.w;
  for (let i = 1, n = 0; stripe && i + 1.4 < length && n < 64; i += 4, n++) {
    const r = layout.vertical
      ? { x: road.x + road.w / 2, y: road.y + i, w: 0.09, h: 1.4 }
      : { x: road.x + i, y: road.y + road.h / 2, w: 1.4, h: 0.09 };
    surface(r, z - 0.075, 0.008, stripe);
  }

  for (const o of layout.objects) {
    surface(o, z + 0.45, 0.09, mat(null, "wood"));
    for (const fraction of [0.15, 0.75])
      surface({ ...o, x: o.x + fraction * o.w, w: o.w * 0.1 }, z + 0.36, 0.36, mat(null, "metal"));
  }
  const trees = layout.plants.filter((p) => p.kind !== "shrub");
  function batch(items, shape, color, pose) {
    if (!items.length) {
      shape.dispose();
      return;
    }
    const mesh = new THREE.InstancedMesh(
      shape,
      new THREE.MeshStandardMaterial({ color, roughness: 0.95, flatShading: true }),
      items.length
    );
    const obj = new THREE.Object3D();
    items.forEach((p, i) => {
      pose(obj, p, i);
      obj.updateMatrix();
      mesh.setMatrixAt(i, obj.matrix);
      mesh.setColorAt(i, new THREE.Color().setScalar(0.76 + (0.24 * ((i * 7) % 11)) / 10));
    });
    mesh.castShadow = mesh.receiveShadow = true;
    root.add(mesh);
  }
  batch(trees, new THREE.CylinderGeometry(0.68, 1, 1, 7), 0x79553e, (o, p) => {
    o.position.set(p.x, z + p.height * 0.24, -p.y);
    o.scale.set(p.radius * 0.14, p.height * 0.48, p.radius * 0.14);
  });
  for (const kind of ["tree", "shrub", "conifer"]) {
    const plants = layout.plants.filter((p) => p.kind === kind);
    const shape =
      kind === "conifer" ? new THREE.ConeGeometry(1, 1, 9) : new THREE.IcosahedronGeometry(1, 1);
    batch(plants, shape, { tree: 0x6e934e, shrub: 0x83964d, conifer: 0x476c58 }[kind], (o, p, i) => {
      const base = kind === "shrub" ? 0 : p.height * 0.28,
        height = p.height - base;
      o.position.set(p.x, z + base + height / 2, -p.y);
      o.rotation.y = i * 2.4;
      o.scale.set(p.radius, kind === "conifer" ? height : height / 2, p.radius * 0.93);
    });
  }
  // Trois lobes décentrés par feuillu, dans la couronne réservée par le générateur.
  const lobes = trees
    .filter((p) => p.kind === "tree")
    .flatMap((p) => [0, 1, 2].map((index) => ({ p, index })));
  batch(lobes, new THREE.IcosahedronGeometry(1, 1), 0x82a65a, (o, { p, index }, i) => {
    const angle = (index * 2 * Math.PI) / 3 + i * 0.17;
    o.position.set(
      p.x + 0.4 * p.radius * Math.cos(angle),
      z + p.height * (0.64 + 0.04 * index),
      -p.y + 0.4 * p.radius * Math.sin(angle)
    );
    o.rotation.y = angle;
    o.scale.set(0.59 * p.radius, 0.21 * p.height, 0.57 * p.radius);
  });
  return { root, layout };
}
