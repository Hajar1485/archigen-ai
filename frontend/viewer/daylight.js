import * as THREE from "three";

// A local linear-light sky supplies the horizon and grazing reflections on glazing.
export function daylightSky() {
  const w=128,h=64, data=new Float32Array(w*h*4);
  const horizon=new THREE.Color("#d4daca"), zenith=new THREE.Color("#7ba5bd");
  const earth=new THREE.Color("#79796a"), sky=new THREE.Color();
  for(let y=0;y<h;y++) for(let x=0;x<w;x++) {
    const altitude=Math.sin(((y+.5)/h-.5)*Math.PI);
    sky.copy(horizon).lerp(altitude<0?earth:zenith,Math.pow(Math.abs(altitude),.65));
    const azimuth=(x+.5)/w*Math.PI*2;
    const glow=Math.exp(-14*(1-Math.cos(azimuth-.7))-28*(altitude-.35)**2);
    const at=4*(y*w+x);
    data.set([sky.r+1.8*glow,sky.g+1.5*glow,sky.b+1.1*glow,1],at);
  }
  const map=new THREE.DataTexture(data,w,h,THREE.RGBAFormat,THREE.FloatType);
  map.mapping=THREE.EquirectangularReflectionMapping;
  map.magFilter=map.minFilter=THREE.LinearFilter;
  map.needsUpdate=true;
  return map;
}
