import test from "node:test";
import assert from "node:assert/strict";
import {preparePlan} from "../../frontend/viewer/geometry.js";
import {area,footprint,inside,offsetRing} from "../../frontend/viewer/footprint.js";
import {roofPlanes,elevation} from "../../frontend/viewer/roof-planes.js";
import {buildRoof} from "../../frontend/viewer/roof.js";
import {createSurfaceLibrary} from "../../frontend/viewer/materials.js";
import {disposeTree} from "../../frontend/viewer/model.js";
import {samplePlan,contours} from "./roof-fixtures.js";

const library=createSurfaceLibrary();
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} differs from ${b}`);
const cross=(a,b,p)=>(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);
for(const key of Object.keys(contours)) for(const kind of ["flat","gable","hip"]){
  test(key+" / "+kind+" roof coverage, joins and canonical preservation",()=>{
    const raw=samplePlan(key),original=JSON.stringify(raw), plan=preparePlan(raw);
    const roof=buildRoof(plan,library,{profile:kind});
    assert.equal(roof.warning,"");assert.equal(roof.kind,kind);
    close(roof.patches.reduce((a,p)=>a+area(p.points),0),area(roof.ring));
    let topArea=0,bottomArea=0;
    for(const mesh of roof.root.children){
      const pos=mesh.geometry.attributes.position;
      for(const value of pos.array) assert.ok(Number.isFinite(value));
      if(!mesh.userData.roofShell) continue; // Ridge and drainage trim do not define the shell.
      for(let i=0;i<pos.count;i+=3){
        const points=[i,i+1,i+2].map(j=>[pos.getX(j),-pos.getZ(j)]);
        const signed=area(points);
        if(signed>0) topArea+=signed; else bottomArea-=signed;
      }
    }
    assert.ok(Math.abs(topArea-area(roof.ring))<.0001,"triangulated upper surface");
    assert.ok(Math.abs(bottomArea-area(roof.ring))<.0001,"closed underside");
    if(kind!=="flat"){
      const cells=roof.patches;
      for(const {points,plane} of cells){
        const center=points.reduce((c,p)=>[c[0]+p[0]/points.length,c[1]+p[1]/points.length],[0,0]);
        assert.ok(inside(roof.ring,...center));
        const owners=cells.filter(p=>p.points.every((a,i)=>cross(a,p.points[(i+1)%p.points.length],center)>=-1e-8));
        assert.equal(owners.length,1);
        for(const point of points){
          for(const neighbor of cells.filter(p=>p.points.every((a,i)=>cross(a,p.points[(i+1)%p.points.length],point)>=-1e-8))){
            close(elevation(plane,point),elevation(neighbor.plane,point));
          }
        }
      }
    }
    assert.equal(JSON.stringify(raw),original);
    disposeTree(roof.root);
  });
}
test("split and reversed walls trace the same footprint",()=>{
  const raw=samplePlan("rectangle"),w=raw.walls.shift();
  raw.openings=raw.openings.filter(o=>o.wall_id!==w.id);
  raw.walls.push({...w,x2:4},{...w,id:"split",x1:12,x2:4});
  close(area(footprint(preparePlan(raw))),area(footprint(preparePlan(samplePlan("rectangle")))));
});
test("a split imported facade with mixed wall widths still has a closed roof contour",()=>{
  const raw=samplePlan("rectangle"),w=raw.walls.shift();
  raw.source="imported";
  raw.import_metadata={scale_status:"calibrated",meters_per_pixel:.025,scale_provenance:"Printed fixture dimension"};
  raw.openings=raw.openings.filter(o=>o.wall_id!==w.id);
  raw.walls.push({...w,x2:4,thickness:.25},{...w,id:"split",x1:12,x2:4,thickness:.18});
  const original=JSON.stringify(raw), plan=preparePlan(raw);
  const roof=buildRoof(plan,library);
  assert.equal(roof.warning,"");
  assert.ok(roof.root.children.some(mesh=>mesh.userData.roofShell));
  assert.equal(JSON.stringify(raw),original);
  disposeTree(roof.root);
});
test("a measured partition ending on a snapped facade cannot invalidate the roof",()=>{
  const raw=samplePlan("rectangle");
  const shift=.00000004;
  for(const wall of raw.walls){wall.x1+=shift;wall.x2+=shift;}
  for(const room of raw.rooms) room.x+=shift;
  raw.walls.push({id:"measured-partition",exterior:false,x1:5,y1:4,x2:12+shift,y2:4,thickness:.15});
  const plan=preparePlan(raw);
  assert.ok(footprint(plan));
  raw.walls.at(-1).x2+=.002;
  assert.equal(footprint(preparePlan(raw)),null);
});
test("open, branched, crossing and disconnected exteriors and rooms spanning a notch fail closed",()=>{
  for(const modify of [
    r=>r.walls.pop(), r=>r.walls.push({...r.walls[0],id:"duplicate"}),
    r=>{r.walls[0].y2+=1;},
    r=>r.walls.push(...samplePlan("rectangle").walls.map(w=>({...w,id:w.id+"b",x1:w.x1+30,x2:w.x2+30}))),
    r=>r.rooms.push({id:"over-notch",x:1,y:1,w:10,h:8}),
    r=>r.walls.push({id:"outside-partition",exterior:false,x1:2,y1:2,x2:12,y2:2})
  ]){
    const raw=samplePlan("U");raw.openings=[]; modify(raw);
    const roof=buildRoof(preparePlan(raw),library);
    assert.match(roof.warning,/contour/);assert.equal(roof.root.children.length,0);
  }
});
test("collapsed notches and unsupported shed profiles have explicit fallbacks",()=>{
  assert.equal(offsetRing(contours.U,contours.U.map(()=>3)),null);
  const plan=preparePlan(samplePlan("L"));
  const roof=buildRoof(plan,library,{profile:"shed"});
  assert.equal(roof.kind,"flat"); assert.match(roof.note,/Dalle plate/);
  disposeTree(roof.root);
});
test("rectangular hip ridge and gable deliver their intended pitch",()=>{
  for(const kind of ["hip","gable"]) {
    const patches=roofPlanes(contours.rectangle,kind);
    const peak=Math.max(...patches.flatMap(p=>p.points.map(v=>elevation(p.plane,v))));
    close(peak,4);
    assert.ok(patches.every(p=>Math.hypot(...p.plane.slice(0,2))===1));
  }
});
test("self-crossing orthogonal loop is rejected independently of room positions",()=>{
  const points=[[0,0],[6,0],[6,6],[3,6],[3,-2],[8,-2],[8,8],[0,8]];
  const walls=points.map(([x1,y1],i)=>{
    const [x2,y2]=points[(i+1)%points.length];
    return {id:String(i),x1,y1,x2,y2,exterior:true,thickness:.2};
  });
  assert.equal(footprint({walls,floors:[]}),null);
});
test.after(()=>library.dispose());
