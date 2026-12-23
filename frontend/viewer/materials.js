import * as THREE from "three";
import { randomSequence } from "./site-geometry.js";

const defaults = {
  plaster: "#efdfca",
  concrete: "#c2b6a4",
  wood: "#bb8a60",
  tile: "#c8cfc8",
  glass: "#8dbfcb",
  metal: "#53635d",
  slate: "#626d78",
  asphalt: "#50545a",
  grass: "#8da569",
  soil: "#907657"
};
// Échantillon périodique en espace UV métrique, fabriqué localement et partagé par matériau.
function pattern(kind, repeat) {
  const size = 128,
    pixels = new Uint8Array(size * size * 4),
    random = randomSequence(301);
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++) {
      let v = 243 - random() * (kind === "grass" || kind === "asphalt" ? 48 : 12);
      const wave = Math.PI * 2 / size;
      if (kind === "grass" || kind === "soil") {
        v -= 2 * (1 + Math.sin(x*wave*2 + Math.cos(y*wave*3))) + random()*12;
      }
      if (kind === "concrete" && (x < 1 || y < 1)) v -= 28;
      if (kind === "slate") v -= 8 * (1 + Math.cos(x*wave*8));
      if (kind === "wood")
        v -= 10 * (1 + Math.sin(x * 0.49 + Math.sin((y * Math.PI) / 64) * 2)) + (x % 32 === 0 ? 35 : 0);
      if (kind === "slate" || kind === "tile") {
        const joint =
          y % 32 < 2 || (x + (kind === "slate" && Math.floor(y / 32) % 2 ? 16 : 0)) % 32 < 2;
        if (joint) v -= 45;
      }
      pixels.set([v, v, v, 255], 4 * (y * size + x));
    }
  const t = new THREE.DataTexture(pixels, size, size);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.setScalar(1 / repeat);
  t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.needsUpdate = true;
  return t;
}
export function palette(catalog = {}) {
  const cache = new Map();
  return (id, fallback, glass = false) => {
    const key = JSON.stringify([id, fallback, glass]);
    if (!cache.has(key)) {
      const item = catalog[id] ?? {},
        kind = item.kind ?? fallback;
      const m = new (glass ? THREE.MeshPhysicalMaterial : THREE.MeshStandardMaterial)({
        color: item.color ?? defaults[kind],
        roughness: item.roughness ?? (glass ? 0.18 : 0.85),
        metalness: kind === "metal" ? 0.32 : 0,
        transparent: glass,
        opacity: glass ? 0.33 : 1,
        ...(glass ? { clearcoat: 1, clearcoatRoughness: .08, envMapIntensity: 1.25 } : {}),
        depthWrite: !glass
      });
      if (!glass) {
        m.map = pattern(item.texture ?? kind, item.repeat_m ?? 1);
        m.bumpMap = m.map;
        m.bumpScale = kind === "slate" ? .025 : .009;
        m.map.anisotropy = 4;
      }
      cache.set(key, m);
    }
    return cache.get(key);
  };
}
// Boîtes dimensionnées avant la pose. Une unité UV correspond à un mètre sur chaque face.
export function boxFactory() {
  const shapes = new Map();
  return (group, position, size, material, angle = 0) => {
    const key = size.join(",");
    if (!shapes.has(key)) {
      const [w, h, d] = size,
        g = new THREE.BoxGeometry(w, h, d),
        uv = g.attributes.uv;
      for (let i = 0; i < uv.count; i++) {
        const face = Math.floor(i / 4);
        uv.setXY(i, uv.getX(i) * (face < 2 ? d : w), uv.getY(i) * (face === 2 || face === 3 ? d : h));
      }
      shapes.set(key, g);
    }
    const mesh = new THREE.Mesh(shapes.get(key), material);
    mesh.position.fromArray(position);
    mesh.rotation.y = angle;
    mesh.castShadow = mesh.receiveShadow = true;
    group.add(mesh);
    return mesh;
  };
}
