import * as THREE from "three";
import { randomSequence } from "./site-geometry.js";

const horizon = new THREE.Color("#b7c8d5");
const zenith = new THREE.Color("#527fa9");
const cloud = new THREE.Color("#e8edef");
const earth = new THREE.Color("#8a8475");
const tint = new THREE.Color("#f8dfb8");

// The fog uniform is composited after tone mapping. Match the displayed sky horizon.
export const daylightColor = new THREE.Color("#bac4cb");
export const sunDirection = new THREE.Vector3(-1,.83,.64).normalize();

// Periodic noise in longitude creates soft cloud banks without external images.
function cloudField() {
  const random = randomSequence(631);
  const octaves = [12,24,48,96].map(width => ({
    width, height:width/2,
    values: Float32Array.from({length:width*width/2},random)
  }));
  return (u,v)=>octaves.reduce((sum,{width,height,values},i)=>{
    const x=u*width,y=v*(height-1), ix=Math.floor(x),iy=Math.floor(y);
    let a=x-ix,b=y-iy;
    a=a*a*(3-2*a);
    b=b*b*(3-2*b);
    const next=(ix+1)%width, row=iy*width, upper=Math.min(iy+1,height-1)*width;
    return sum+(.53**i)*THREE.MathUtils.lerp(
      THREE.MathUtils.lerp(values[row+ix],values[row+next],a),
      THREE.MathUtils.lerp(values[upper+ix],values[upper+next],a),b);
  },0);
}

export function daylightSky() {
  const width=512, height=256, data=new Float32Array(width*height*4);
  const shade=new THREE.Color(), direction=new THREE.Vector3(), clouds=cloudField();
  for(let y=0;y<height;y++){
    const altitude=((y+.5)/height-.5)*Math.PI;
    const sinAlt=Math.sin(altitude), cosAlt=Math.cos(altitude);
    for(let x=0;x<width;x++){
      const u=(x+.5)/width, angle=u*2*Math.PI-Math.PI;
      direction.set(cosAlt*Math.cos(angle),sinAlt,cosAlt*Math.sin(angle));
      shade.copy(horizon).lerp(sinAlt>0?zenith:earth,sinAlt>0 ? sinAlt**.54 : THREE.MathUtils.smoothstep(-sinAlt,.015,.65));
      if(sinAlt>0){
        const drift=clouds(u, .21+Math.sqrt(sinAlt)*.57);
        const coverage=THREE.MathUtils.smoothstep(drift,.77,1.18);
        shade.lerp(cloud,coverage*THREE.MathUtils.smoothstep(sinAlt,0,.11)*.87);
        // Broad circumsolar glow, matched to the directional light.
        const glow=.33*Math.max(0,direction.dot(sunDirection))**20;
        shade.r+=glow*tint.r;
        shade.g+=glow*tint.g;
        shade.b+=glow*tint.b;
      }
      const i=(y*width+x)*4;
      data.set([shade.r,shade.g,shade.b,1],i);
    }
  }
  const texture=new THREE.DataTexture(data,width,height,THREE.RGBAFormat,THREE.FloatType);
  texture.mapping=THREE.EquirectangularReflectionMapping;
  texture.magFilter=texture.minFilter=THREE.LinearFilter;
  texture.needsUpdate=true;
  return texture;
}
