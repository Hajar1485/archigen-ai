import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {Box3, Mesh, MeshBasicMaterial, Raycaster, Vector3} from "three";
import {preparePlan, solidBands} from "../../frontend/viewer/geometry.js";
import {buildDetails} from "../../frontend/viewer/details.js";
import {buildModel, disposeTree} from "../../frontend/viewer/model.js";
import {daylightRatio, finishRuns, skirtingRuns} from "../../frontend/viewer/interior-layout.js";
import {wallMeshGeometry} from "../../frontend/viewer/wall-mesh.js";
import {createSurfaceLibrary} from "../../frontend/viewer/materials.js";
import {samplePlan} from "./roof-fixtures.js";

const example=()=>JSON.parse(readFileSync(new URL("../../data/examples/residential_v2.json",import.meta.url)));
const library=createSurfaceLibrary();

test("bathroom and bedroom finishes stay on opposite sides and preserve wall openings",()=>{
  const raw=example(), plan=preparePlan(raw);
  const wall=plan.walls.find(w=>w.id==="bath-partition");
  const runs=finishRuns(plan).get(wall.id);
  assert.equal(runs.get(1)[0].room.id,"bath");
  assert.equal(runs.get(-1)[0].room.id,"bed2");
  const mesh=buildModel(plan,false,library);
  const partition=mesh.layers.interior.children.find(o=>o.userData.wallId===wall.id);
  const tile=partition.geometry.groups.find(g=>g.materialIndex===2);
  assert.ok(tile.count>0);
  const positions=partition.geometry.attributes.position;
  const index=partition.geometry.index;
  for(let i=tile.start;i<tile.start+tile.count;i++) {
    const at=index.getX(i);
    assert.ok(Math.abs(positions.getZ(at)-wall.thickness/2)<1e-6);
    assert.ok(positions.getY(at)<=2.101);
  }
  const door=plan.walls.find(w=>w.id==="hall-north"), o=door.openings[0];
  const surfaces=new Map([[1,[{start:0,end:door.length,tileHeight:1.18,tile:2}]]]);
  const geometry=wallMeshGeometry(solidBands(door.start,door.end,plan.height,door.openings),door.thickness,0,surfaces);
  const object=new Mesh(geometry,new MeshBasicMaterial());
  const ray=new Raycaster(new Vector3(o.offset+o.width/2,1,2),new Vector3(0,0,-1));
  assert.equal(ray.intersectObject(object).length,0);
  geometry.dispose();
  object.material.dispose();
  disposeTree(mesh.root);
});

test("floor-level bays interrupt skirting while raised windows retain it",()=>{
  const plan=preparePlan(example()), mappings=finishRuns(plan);
  const wall=plan.walls.find(w=>w.id==="west");
  const door=wall.openings[0];
  const spans=[...mappings.get(wall.id).values()].flatMap(runs=>runs.flatMap(r=>skirtingRuns(wall,r,.1)));
  assert.ok(spans.length>0);
  for(const [a,b] of spans) assert.ok(b<=door.offset || a>=door.offset+door.width);
  const south=plan.walls.find(w=>w.id==="south");
  const run=mappings.get(south.id).get(-1)[0];
  assert.deepEqual(skirtingRuns(south,run,.1),[[run.start,run.end]]);
  assert.ok(daylightRatio(plan,run.room,mappings)>0);
  assert.equal(daylightRatio(plan,plan.floors.find(r=>r.id==="hall"),mappings),0);
});

test("calibrated open L-shaped space gets separate ceiling zones and preserves its original JSON",()=>{
  const raw=samplePlan("L");
  raw.schema_version="1.1.0";
  raw.source="imported";
  raw.import_metadata={scale_status:"calibrated",meters_per_pixel:.025,scale_provenance:"Fixture",
    spaces:[{id:"open-L",room_ids:raw.rooms.map(r=>r.id)}]};
  const json=JSON.stringify(raw), plan=preparePlan(JSON.parse(json));
  const {root,interior}=buildModel(plan,false,library,"traditionnel");
  const points=interior.ceiling.children[0].geometry.attributes.position;
  assert.equal(points.count,raw.rooms.length*6);
  for(let i=0;i<points.count;i++){
    assert.ok(Math.abs(points.getY(i)-(plan.height-.0015))<1e-6);
    assert.ok(points.getX(i)<=6 || points.getZ(i)>=-4);
  }
  const down=new Raycaster(new Vector3(2,1,-2),new Vector3(0,1,0));
  assert.ok(down.intersectObject(interior.ceiling,true).length>0);
  down.ray.origin.set(8,1,-7);
  assert.equal(down.intersectObject(interior.ceiling,true).length,0);
  const cut=buildModel(plan,true,library,"traditionnel");
  assert.equal(cut.interior.ceiling.children.length,0);
  assert.ok(new Box3().setFromObject(cut.root).max.y<=.851);
  assert.equal(JSON.stringify(raw),json);
  assert.equal(JSON.stringify(plan.design),"{}");
  disposeTree(root);
  disposeTree(cut.root);
});

test("small and normal door assemblies preserve horizontal extent and finish floor level",()=>{
  const raw=example();
  const door=raw.openings.find(o=>o.id==="bath-door");
  for(const width of [.09,.8]){
    door.width=width;
    const plan=preparePlan(raw), details=buildDetails(plan,plan.height);
    details.root.updateMatrixWorld(true);
    const pieces=[];
    details.parts.interior.traverse(o=>{if(o.isMesh && o.userData.openingId===door.id) pieces.push(o);});
    const wall=plan.walls.find(w=>w.id===door.wall_id);
    for(const object of pieces){
      const b=new Box3().setFromObject(object);
      assert.ok(b.min.x>=wall.x1+door.offset-1e-6 && b.max.x<=wall.x1+door.offset+width+1e-6);
      assert.ok(b.max.y<=door.height+1e-6 && b.min.y>=-.02201);
    }
    disposeTree(details.root);
  }
});

test.after(()=>library.dispose());
