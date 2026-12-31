import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {preparePlan} from "../../frontend/viewer/geometry.js";
import {siteLayout} from "../../frontend/viewer/site-geometry.js";
import {createWalkWorld,WALK_RADIUS} from "../../frontend/viewer/walk-world.js";
import {samplePlan} from "./roof-fixtures.js";

const sample=()=>JSON.parse(readFileSync(new URL("../../data/examples/simple_floorplan.json",import.meta.url)));
function make(raw=sample(),furniture=[]){
  const plan=preparePlan(raw);
  return createWalkWorld(plan,siteLayout(plan),furniture);
}
const visitor={x:2.25,y:.31};

test("closed entrance blocks movement and a hinged leaf opens a usable threshold",()=>{
  const raw=sample(), before=JSON.stringify(raw), world=make(raw);
  world.configure(true,false);
  const at=world.entryPose();
  assert.equal(world.roomAt(at),undefined);
  const door=world.nearby(at,at.yaw);
  assert.equal(door.id,"entrance");
  const stopped=world.move(at,0,2.2);
  const leafDepth=door.thickness/2+.025;
  assert.ok(stopped.y<=door.path.y-WALK_RADIUS-leafDepth-.074);
  assert.ok(world.toggle(door,at));
  for(let i=0;i<24;i++) world.advanceDoors(.025,at);
  const inside=world.move(at,0,2.2);
  assert.equal(world.roomAt(inside).name,"Séjour");
  assert.ok(Math.abs(world.level(at))<.16 && world.level(inside)===0);
  assert.equal(JSON.stringify(raw),before);
  assert.ok(world.toggle(door,at));
  for(let i=0;i<24;i++) world.advanceDoors(.025,at);
  assert.ok(world.move(at,0,2.2).y<.9);
});

test("windows, walls and the modelled outdoor boundary prevent long-step tunnelling",()=>{
  const world=make();
  world.configure(true,false);
  const start=world.roomPose("room:living");
  const north=world.move(start,0,30);
  assert.ok(north.y<=4.9-WALK_RADIUS+.001);
  const west=world.move(start,-30,0);
  assert.ok(west.x>=1.1+WALK_RADIUS-.001);
  const exterior=world.entryPose();
  assert.ok(world.valid(world.move(exterior,-30,-10)));
  world.configure(false,false);
  assert.equal(world.valid(exterior),false);
});

test("room-to-room passage respects collision and furnishing visibility",()=>{
  const world=make(sample(),[{x:3.9,y:2.2,w:.6,h:.7,height:1.8}]);
  const approach={x:3.3,y:2.55};
  world.configure(false,true);
  assert.ok(world.move(approach,1.5,0).x<3.9-WALK_RADIUS+.04);
  world.configure(false,false);
  assert.ok(world.move(approach,1.5,0).x>4.55);
  const door=world.doors.get("interior");
  const v={x:4.30,y:door.path.y};
  assert.equal(world.nearby(v,Math.PI/2),door);
  assert.ok(world.toggle(door,v));
  for(let i=0;i<25;i++) world.advanceDoors(.025,v);
  assert.equal(world.roomAt(world.move(v,1.8,0)).id,"room:bed");
  const bedroom=world.roomPose("room:bed");
  assert.ok(world.valid(bedroom));
  assert.equal(world.roomAt(bedroom).id,"room:bed");
});

test("undersized openings and blocked or sliding leaves stay closed",()=>{
  const narrow=sample();
  narrow.openings.find(o=>o.id==="entrance").width=.36;
  const noPass=make(narrow);
  noPass.configure(true,false);
  assert.equal(noPass.doors.has("entrance"),false);
  const blocking=[{x:1.75,y:.41,w:.25,h:.49,height:1.7},{x:1.75,y:1.11,w:.25,h:.49,height:1.7}];
  const world=make(sample(),blocking);
  world.configure(true,true);
  assert.equal(world.toggle(world.doors.get("entrance"),visitor),false);
  const sliding=sample();
  sliding.visualization={doors:{entrance:{operation:"sliding"}}};
  const fixed=make(sliding);
  fixed.configure(true,false);
  assert.equal(fixed.toggle(fixed.doors.get("entrance"),visitor),false);
});

test("calibrated grouped rooms keep measured area and respect an L-shaped walking boundary",()=>{
  const raw=samplePlan("L");
  raw.source="imported";
  raw.import_metadata={scale_status:"calibrated",meters_per_pixel:.028,scale_provenance:"Test",
    spaces:[{id:"L-room",name:"Pièce en L",room_ids:raw.rooms.map(r=>r.id)}]};
  const world=make(raw);
  world.configure(false,false);
  const room=world.rooms[0];
  assert.equal(room.id,"space:L-room");
  assert.equal(room.area,78);
  assert.ok(world.valid(world.roomPose(room.id)));
  assert.equal(world.valid({x:9,y:7}),false);
  assert.ok(world.move({x:3,y:6},12,0).x<6-WALK_RADIUS);
});
