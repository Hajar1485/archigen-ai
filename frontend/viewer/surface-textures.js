import * as THREE from "three";

const size = 256;
const fract = x => x - Math.floor(x);
const clamp = x => Math.min(1, Math.max(0, x));

function hash(x, y, seed) {
  const n = Math.imul(x + seed, 374761393) ^ Math.imul(y + 31, 668265263);
  return ((Math.imul(n ^ (n >>> 13), 1274126177) >>> 0) / 4294967296);
}

function noise(u, v, nx, ny, seed) {
  const x = u*nx, y = v*ny, ix = Math.floor(x), iy = Math.floor(y);
  const fx = fract(x), fy = fract(y);
  const a = fx*fx*(3-2*fx), b = fy*fy*(3-2*fy);
  const x0 = ix % nx, y0 = iy % ny, x1 = (ix+1) % nx, y1 = (iy+1) % ny;
  return THREE.MathUtils.lerp(
    THREE.MathUtils.lerp(hash(x0,y0,seed), hash(x1,y0,seed), a),
    THREE.MathUtils.lerp(hash(x0,y1,seed), hash(x1,y1,seed), a), b);
}

const ground = new Set(["grass", "soil", "asphalt"]);
const dimensions = {
  grass: [2.8, 2.8], soil: [1.4, 1.4], asphalt: [1.6, 1.6],
  plaster: [.8,.8], concrete: [1.5,1.5], paint: [.7,.7], metal: [.6,.6],
  wood: [2.8,.84], veneer: [.8,2.4], tile: [2.4,2.4], paver: [2.4,2.4], slate: [1.44,1.2],
  porcelain: [1.2,1.2], stoneware: [2.4,2.4], walltile: [1.2,.8],
};

function pixel(kind, u, v, x, y) {
  const fine = noise(u,v,96,96,13), medium = noise(u,v,27,27,37);
  const cloud = noise(u,v,4,5,23), grit = hash(x,y,29);
  let value = .94 + (fine-.5)*.05 + (medium-.5)*.04 + (cloud-.5)*.06;
  let height = (fine-.5)*.4 + (grit-.5)*.14;
  let rough = .94, tint = [1,1,1];

  if (ground.has(kind)) {
    const fleck = Math.max(0, grit-.77);
    value = .83 + .16*(cloud-.5) + .14*(medium-.5) + .20*(fine-.5) + fleck*.32;
    height += medium*.45 + fleck;

    if (kind === "grass") {
      value = .91 + .06*(medium-.5) + .15*(fine-.5) + .12*(grit-.5);
      tint = [1+.028*(fine-.5),1,.94+.07*fine];
      height = .32*fine + .13*grit;
    }
    if (kind === "asphalt") value = .87 + .04*(medium-.5) + .22*(fine-.5) + fleck*.32;
    if (kind === "soil") tint = [1, .95+.06*cloud, .88+.10*medium];
  } else if (kind === "wood" || kind === "veneer") {
    const along = kind==="wood" ? u : v, across = kind==="wood" ? v : u;
    const rows = kind==="wood" ? 5 : 1, row = Math.floor(across*rows);
    const offset = hash(row,0,39), phase = fract(along+offset);
    const grain = Math.sin(2*Math.PI*(across*43 + .8*noise(along,across,4,32,11)));
    const fiber = noise(along,across,8,120,31);
    const seam = kind==="wood" && Math.min(fract(across*rows)*.55,phase,1-phase)<.006;
    value = .92 + .095*(fiber-.5) + .024*grain + .12*(hash(row,1,21)-.6) - (seam?.13:0);
    height = .16*fiber - (seam?.32:0);
    rough = .64;
  } else if (["tile","paver","slate","porcelain","stoneware","walltile"].includes(kind)) {
    const rows = kind==="paver"?8:kind==="slate"?6:4;
    const columns = kind==="slate"?5:4;
    const row = Math.floor(v*rows);
    const shifted = fract(u+(kind==="slate" && row%2?.5/columns:0))*columns;
    const column = Math.floor(shifted);
    const across = fract(shifted), along = fract(v*rows);
    const joint = Math.min(across,1-across,along,1-along);
    const bevel = clamp((joint-(kind==="paver"?.012:.008))*(kind==="walltile"?75:26));
    const variation = kind==="slate" ? .044 : .07;
    value = .93 + variation*(hash(column,row,61)-.5) + .034*(medium-.5) - (kind==="walltile"?.115:.15)*(1-bevel);
    height = bevel*.55 + (kind==="slate"? .08*Math.cos(across*Math.PI*2):0) + .12*fine;
    rough = {tile:.64,slate:.85,porcelain:.72,stoneware:.76,walltile:.53}[kind] ?? .88;
  } else if (kind === "limestone") {
    const bedding = noise(u,v,3,36,49);
    value = .91 + .12*(bedding-.5) + .09*(medium-.5);
    height += .18*bedding;
  } else if (kind === "porcelainSurface") {
    value=.98+.015*(fine-.5);
    height*=.18;
    rough=.34;
  } else if (kind === "metal") rough = .48;
  else if (kind === "paint") {
    value = .97 + .025*(fine-.5);
    height *= .22;
    rough = .83;
  }
  return {value, height, rough:rough + .07*(fine-.5), tint};
}

// Periodic samples and wrapped central differences keep all three maps seamless.
export function surfaceMaps(kind, repeat) {
  const albedo = new Uint8Array(size*size*4);
  const normal = new Uint8Array(albedo.length), roughness = new Uint8Array(albedo.length);
  const heights = new Float32Array(size*size);
  for (let y=0;y<size;y++) for (let x=0;x<size;x++) {
    const {value,height,rough,tint} = pixel(kind,x/size,y/size,x,y), i = y*size+x;
    heights[i] = height;
    albedo.set([...tint.map(t=>Math.round(clamp(t*value)*255)),255],4*i);
    roughness.set([255,Math.round(clamp(rough)*255),255,255],4*i);
  }
  const at = (x,y) => heights[((y+size)%size)*size+(x+size)%size];
  for (let y=0;y<size;y++) for (let x=0;x<size;x++) {
    const dx = at(x-1,y)-at(x+1,y), dy = at(x,y-1)-at(x,y+1);
    const l = Math.hypot(dx,dy,1);
    normal.set([128+127*dx/l,128+127*dy/l,128+127/l,255],4*(y*size+x));
  }
  const [w,h] = repeat ? [repeat,repeat] : dimensions[kind] ?? [1,1];
  function texture(data, colorSpace=THREE.NoColorSpace) {
    const map = new THREE.DataTexture(data,size,size);
    map.colorSpace = colorSpace;
    map.wrapS = map.wrapT = THREE.RepeatWrapping;
    map.repeat.set(1/w,1/h);
    map.magFilter = THREE.LinearFilter;
    map.minFilter = THREE.LinearMipmapLinearFilter;
    map.generateMipmaps = true;
    map.anisotropy = 4;
    map.needsUpdate = true;
    return map;
  }
  return {map:texture(albedo,THREE.SRGBColorSpace), normalMap:texture(normal), roughnessMap:texture(roughness)};
}
