import * as THREE from "three";
import { palette, boxFactory } from "./materials.js";
import { footprint, offsetRing, EPS } from "./footprint.js";
import { roofPlanes, elevation } from "./roof-planes.js";
import { levelRidges } from "./roof-ridges.js";
import { styles } from "./styles.js";
import { mergeMaterials } from "./mesh-batches.js";

// Batch planar polygons by finish. UVs follow each face in physical metres.
function faces(root) {
  const buffers=new Map();
  function face(vertices,material) {
    const normal=new THREE.Vector3(), ab=new THREE.Vector3(), ac=new THREE.Vector3();
    // The first corner of a concave terrace can be reflex. Use the signed area
    // vector of the complete loop to keep its upward normal independent of start.
    for(let i=1;i<vertices.length-1;i++){
      ab.subVectors(vertices[i],vertices[0]); ac.subVectors(vertices[i+1],vertices[0]);
      normal.add(ab.cross(ac));
    }
    if(normal.lengthSq()<1e-16) return;
    normal.normalize();
    const u=Math.abs(normal.y)>.999 ? new THREE.Vector3(1,0,0) :
      new THREE.Vector3().crossVectors(new THREE.Vector3(0,1,0),normal).normalize();
    const v=new THREE.Vector3().crossVectors(normal,u);
    const uv=vertices.map(p=>new THREE.Vector2(p.dot(u),p.dot(v)));
    const buffer=buffers.get(material) ?? {position:[],uv:[]};
    buffers.set(material,buffer);
    for(const tri of THREE.ShapeUtils.triangulateShape(uv,[])) for(const i of tri){
      buffer.position.push(...vertices[i].toArray());buffer.uv.push(uv[i].x,uv[i].y);
    }
  }
  function finish(){
    for(const [material,buffer] of buffers){
      if(!buffer.position.length) continue;
      const g=new THREE.BufferGeometry();
      g.setAttribute("position",new THREE.Float32BufferAttribute(buffer.position,3));
      g.setAttribute("uv",new THREE.Float32BufferAttribute(buffer.uv,2));
      g.computeVertexNormals();
      const mesh=new THREE.Mesh(g,material);
      mesh.castShadow=mesh.receiveShadow=true;
      mesh.userData.roofShell=true;
      root.add(mesh);
    }
  }
  return {face,finish};
}

export function buildRoof(plan,library,options={},layout) {
  const root=new THREE.Group(), outer=footprint(plan);
  if(!outer) return {root,warning:"Toiture indisponible · contour extérieur fermé non vérifié."};
  const spec=plan.design.roof ?? {}, style=styles[options.style] ?? styles.moderne;
  const requested=options.profile && options.profile!=="auto" ? options.profile : (options.style ? style.roof : spec.kind ?? style.roof);
  let kind=requested, note="";
  const boundary=plan.design.site?.boundary ?? (layout && !layout.illustrativeExtent ? layout.plot : null);
  const fits=r=>!boundary || r.every(([x,y])=>x>=boundary.x && x<=boundary.x+boundary.w && y>=boundary.y && y<=boundary.y+boundary.h);
  const specifiedEave=spec.kind===kind ? spec.overhang : undefined;
  const distance=specifiedEave ?? (kind==="flat" ? .065 : .27);
  let ring=offsetRing(outer,outer.map(()=>distance));
  if(!ring || !fits(ring)){ring=outer;note="Débord omis · dégagement insuffisant.";}
  let patches;
  if(kind==="hip" || kind==="gable") patches=roofPlanes(ring,kind,spec.ridge_axis);
  if(kind==="shed" && ring.length===4){
    const k=spec.ridge_axis==="y"?0:1, min=Math.min(...ring.map(p=>p[k]));
    patches=[{points:ring,plane:[1-k,k,-min]}];
  }
  if(!patches){
    if(kind!=="flat") note+=" Dalle plate illustrative · profil incliné non vérifié.";
    kind="flat"; patches=[{points:ring,plane:[0,0,0]}];
  }
  const t=spec.thickness ?? .14, slope=Math.tan((spec.pitch_deg ?? 25)*Math.PI/180);
  const mat=palette(plan.design.materials,library), box=boxFactory(), batch=faces(root);
  const terrace=kind==="flat" && options.terrace!==false;
  const roofMat=mat(terrace?null:spec.material,terrace?"paver":kind==="flat"?"concrete":"slate",false,terrace?"#d1c5ae":undefined);
  const fascia=mat(null,style.trim,false,style.accent), plaster=mat(null,"plaster",false,style.wall);
  const at=(p,h)=>new THREE.Vector3(p[0],h,-p[1]);
  root.position.y=plan.height;
  batch.face([...ring].reverse().map(p=>at(p,0)),plaster);
  const edgeOnRing=(a,b)=>ring.some((p,i)=>{
    const q=ring[(i+1)%ring.length], k=p[0]===q[0]?0:1, along=1-k;
    return Math.abs(a[k]-p[k])<EPS && Math.abs(b[k]-p[k])<EPS &&
      [a,b].every(v=>v[along]>=Math.min(p[along],q[along])-EPS && v[along]<=Math.max(p[along],q[along])+EPS);
  });
  const parapetInner=kind==="flat" ? offsetRing(ring,ring.map(()=>-.13)) : null;
  for(const {points,plane} of patches){
    const top=points.map(p=>at(p,t+slope*Math.max(0,elevation(plane,p))));
    batch.face(parapetInner ? parapetInner.map(p=>at(p,t)) : top,roofMat);
    for(let i=0;i<points.length;i++){
      const j=(i+1)%points.length,a=points[i],b=points[j];
      if(!edgeOnRing(a,b)) continue;
      const ha=top[i].y-t,hb=top[j].y-t;
      if(ha>EPS || hb>EPS) batch.face([at(a,0),at(b,0),at(b,hb),at(a,ha)],plaster);
      batch.face([at(a,ha),at(b,hb),top[j],top[i]],fascia);
    }
  }
  if(kind==="flat"){
    // Build one mitred ring; adjoining parapets share corners on both faces.
    const inner=parapetInner;
    if(inner){
      const h=t+style.parapet;
      for(let i=0;i<ring.length;i++){
        const j=(i+1)%ring.length;
        for(const [a,b] of [[ring[i],ring[j]],[inner[j],inner[i]]]){
          batch.face([at(a,t),at(b,t),at(b,h-.035),at(a,h-.035)],plaster);
          batch.face([at(a,h-.035),at(b,h-.035),at(b,h),at(a,h)],fascia);
        }
        batch.face([at(ring[i],h),at(ring[j],h),at(inner[j],h),at(inner[i],h)],fascia);
      }
    } else note+=" Acrotère omis · largeur insuffisante.";
  } else {
    for(const ridge of levelRidges(patches)){
      const alongX=ridge.fixed===1,mid=(ridge.start+ridge.end)/2,len=ridge.end-ridge.start;
      box(root,[alongX?mid:ridge.at,t+slope*ridge.height+.012,-(alongX?ridge.at:mid)],
        alongX?[len,.048,.09]:[.09,.048,len],roofMat);
    }
  }
  if(kind!=="flat" && layout){
    const metal=mat(null,"metal");
    // Select complete level eaves only. A gable rake has positive height between its ends.
    for(let i=0;i<ring.length;i++){
      const a=ring[i],b=ring[(i+1)%ring.length],dx=b[0]-a[0],dy=b[1]-a[1],len=Math.hypot(dx,dy);
      const nx=dy/len,ny=-dx/len;
      const onEdge=p=>Math.abs((p[0]-a[0])*nx+(p[1]-a[1])*ny)<EPS &&
        (p[0]-a[0])*dx+(p[1]-a[1])*dy>=-EPS && (p[0]-b[0])*dx+(p[1]-b[1])*dy<=EPS;
      if(len<1.5 || patches.some(({points,plane})=>points.some(p=>onEdge(p) && elevation(plane,p)>EPS))) continue;
      const mid=[(a[0]+b[0])/2,(a[1]+b[1])/2];
      const fitsPlot=(x,y)=>x>=layout.plot.x && x<=layout.plot.x+layout.plot.w &&
        y>=layout.plot.y && y<=layout.plot.y+layout.plot.h;
      if(![a,b].every(p=>fitsPlot(p[0]+.10*nx,p[1]+.10*ny))) continue;
      box(root,[mid[0]+nx*.045,t*.45,-mid[1]-ny*.045],
        dx?[len-.04,.075,.09]:[.09,.075,len-.04],metal);
      // Run one outlet along an opening-free wall face on simple pitched roofs.
      if(ring.length!==4) continue;
      const x=a[0]+dx/len*.55,y=a[1]+dy/len*.55;
      const wall=plan.walls.find(w=>{
        const s=(x-w.x1)*w.ux+(y-w.y1)*w.uy;
        const d=(x-w.x1)*nx+(y-w.y1)*ny-w.thickness/2;
        return w.exterior && Math.abs(w.ux*nx+w.uy*ny)<EPS && d>=-EPS && d<=distance+EPS &&
          s>.15 && s<w.length-.15 && w.openings.every(o=>s<o.offset-.15 || s>o.offset+o.width+.15);
      });
      if(!wall) continue;
      const inset=(x-wall.x1)*nx+(y-wall.y1)*ny-wall.thickness/2-.04;
      if(inset<0) continue;
      const px=x-inset*nx,py=y-inset*ny;
      const occupied=[...layout.reservations,...layout.objects,...layout.plants.map(p=>({x:p.x-p.radius,y:p.y-p.radius,w:2*p.radius,h:2*p.radius}))];
      if(occupied.some(r=>px+.04>r.x && px-.04<r.x+r.w && py+.04>r.y && py-.04<r.y+r.h)) continue;
      const bottom=layout.elevation-plan.height+.10, top=t*.45;
      box(root,[px,(top+bottom)/2,-py],[.065,top-bottom,.065],metal);
      box(root,[(x+nx*.045+px)/2,top,-(y+ny*.045+py)/2],
        dx?[.065,.065,inset+.045]:[inset+.045,.065,.065],metal);
    }
  }
  mergeMaterials(root,[...root.children]);
  batch.finish();
  return {root,warning:"",note:note.trim(),kind,ring,patches};
}
