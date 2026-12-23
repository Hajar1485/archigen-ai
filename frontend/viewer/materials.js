import * as THREE from "three";
import { surfaceMaps } from "./surface-textures.js";

const defaults = {
  plaster: "#e8dcc7", paint: "#eeeae0", concrete: "#b4ab9b",
  wood: "#bf9b72", veneer: "#ad7e53", tile: "#c7c1b6", paver: "#b6afa1",
  glass: "#dbe9e9", metal: "#59605e", slate: "#52606c",
  asphalt: "#474a4a", grass: "#87935a", soil: "#80684e"
};

// World-space variation keeps the lawn continuous across its surface strips.
function terrainVariation(shader) {
  shader.vertexShader = shader.vertexShader.replace("#include <common>", "#include <common>\nvarying vec2 terrainXZ;")
    .replace("#include <worldpos_vertex>", "#include <worldpos_vertex>\nterrainXZ = (modelMatrix * vec4(transformed, 1.0)).xz;");
  shader.fragmentShader = shader.fragmentShader.replace("#include <common>", `#include <common>
    varying vec2 terrainXZ;
    float terrainHash(vec2 p) { return fract(sin(dot(p, vec2(127.1,311.7)))*43758.5453); }
    float terrainNoise(vec2 p) {
      vec2 c = floor(p), f = fract(p);
      f = f*f*(3.0-2.0*f);
      return mix(mix(terrainHash(c),terrainHash(c+vec2(1,0)),f.x),
        mix(terrainHash(c+vec2(0,1)),terrainHash(c+vec2(1,1)),f.x),f.y);
    }`).replace("#include <map_fragment>", `#include <map_fragment>
    vec2 diagonal = mat2(.87,.50,-.50,.87)*terrainXZ;
    float patches = .52*terrainNoise(diagonal*.24)+.33*terrainNoise(terrainXZ*.79)+.15*terrainNoise(diagonal*2.62);
    diffuseColor.rgb *= mix(vec3(.73,.79,.64),vec3(1.18,1.14,1.02),patches);`);
}


function paintedWallContact(shader) {
  shader.vertexShader = shader.vertexShader.replace("#include <common>", "#include <common>\nvarying float wallHeight;")
    .replace("#include <begin_vertex>", "#include <begin_vertex>\nwallHeight = position.y;");
  shader.fragmentShader = shader.fragmentShader.replace("#include <common>", "#include <common>\nvarying float wallHeight;")
    .replace("#include <aomap_fragment>", `#include <aomap_fragment>
      reflectedLight.indirectDiffuse *= mix(.79,1.0,smoothstep(0.0,.22,wallHeight));`);
}
function glassFresnel(shader) {
  shader.fragmentShader = shader.fragmentShader.replace("#include <opaque_fragment>", `
    float edge = 1.0 - abs(dot(normal, normalize(vViewPosition)));
    diffuseColor.a = mix(diffuseColor.a, .52, edge*edge*edge);
    #include <opaque_fragment>`);
}

export function createSurfaceLibrary() {
  const originals = new Map();
  return {
    get(kind) {
      if (!originals.has(kind)) {
        const maps = surfaceMaps(kind);
        for (const map of Object.values(maps)) map.userData.sharedSurface = true;
        originals.set(kind, maps);
      }
      return originals.get(kind);
    },
    dispose() {
      for (const maps of originals.values()) for (const map of Object.values(maps)) map.dispose();
      originals.clear();
    }
  };
}

export function palette(catalog = {}, library) {
  const cache = new Map(), textures = new Map();
  function mapsFor(kind, repeat) {
    const key = JSON.stringify([kind, repeat]);
    if (!textures.has(key)) {
      const original = library?.get(kind);
      const maps = !original ? surfaceMaps(kind, repeat) : !repeat ? original :
        Object.fromEntries(Object.entries(original).map(([name,map]) => {
          const clone = map.clone();
          clone.repeat.setScalar(1/repeat);
          clone.userData.sharedSurface = false;
          return [name,clone];
        }));
      textures.set(key,maps);
    }
    return textures.get(key);
  }
  return (id, fallback, glass = false, color) => {
    const item = catalog[id] ?? {};
    const kind = item.kind ?? fallback;
    const key = JSON.stringify([id, kind, glass, color]);
    if (!cache.has(key)) {
      const m = new (glass ? THREE.MeshPhysicalMaterial : THREE.MeshStandardMaterial)({
        color: item.color ?? color ?? defaults[kind],
        roughness: item.roughness ?? (glass ? .13 : 1),
        metalness: kind === "metal" ? .42 : 0,
        transparent: glass,
        opacity: glass ? .22 : 1,
        depthWrite: !glass
      });
      if (glass) {
        m.envMapIntensity = 1.8;
        m.onBeforeCompile = glassFresnel;
      } else {
        const texture = item.texture ?? kind;
        Object.assign(m,mapsFor(texture,item.repeat_m));
        if (item.roughness !== undefined) m.roughnessMap = null;
        m.normalScale.setScalar(texture === "slate" || texture === "paver" ? .53 : .32);
        if (kind==="grass" || kind==="soil") m.onBeforeCompile = terrainVariation;
        if (kind==="paint") m.onBeforeCompile = paintedWallContact;
      }
      cache.set(key,m);
    }
    return cache.get(key);
  };
}

// A UV unit is one metre. Site surfaces use a shared horizontal origin.
export function boxFactory() {
  const shapes = new Map();
  return (group, position, size, material, angle = 0, horizontalOrigin) => {
    const key = [...size,...(horizontalOrigin ?? [])].join(",");
    if (!shapes.has(key)) {
      const [w, h, d] = size, g = new THREE.BoxGeometry(w, h, d), uv = g.attributes.uv;
      for (let i = 0; i < uv.count; i++) {
        const face = Math.floor(i / 4);
        const horizontal = face === 2 || face === 3;
        const u = uv.getX(i) * (face < 2 ? d : w);
        const v = uv.getY(i) * (horizontal ? d : h);
        const [x,z] = horizontal && horizontalOrigin ? horizontalOrigin : [0,0];
        uv.setXY(i, u+x, v+z);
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
