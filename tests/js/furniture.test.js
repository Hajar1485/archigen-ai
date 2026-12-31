import assert from "node:assert/strict";
import test from "node:test";
import {readFileSync} from "node:fs";
import {Group,Box3} from "three";
import {preparePlan} from "../../frontend/viewer/geometry.js";
import {roomBounds} from "../../frontend/viewer/interior-layout.js";
import {buildNavigation,circulationOpen,coveredByZones,furnishPlan,furnishingConstraints,
  overlapsWallBox,permitsFurniture,viewingPair} from "../../frontend/viewer/furniture-layout.js";
import {buildFurniture} from "../../frontend/viewer/furniture-render.js";
import {palette,createSurfaceLibrary} from "../../frontend/viewer/materials.js";
import {disposeTree} from "../../frontend/viewer/model.js";
import {samplePlan} from "./roof-fixtures.js";

const raw=()=>JSON.parse(readFileSync(new URL("../../data/examples/residential_v2.json",import.meta.url)));
const zone=room=>{
  const [x,y,endX,endY]=roomBounds(room);
  return {x,y,w:endX-x,h:endY-y};
};
const freeze=o=>{
  if(o && typeof o==="object"){Object.values(o).forEach(freeze);Object.freeze(o);}
  return o;
};

test("all five room types are furnished deterministically within V2 measurements",()=>{
  const input=raw();
  input.rooms.find(r=>r.id==="bed2").type="dining";
  input.visualization.furniture=[];
  const initial=JSON.stringify(input);
  const plan=preparePlan(freeze(input)), layout=furnishPlan(plan);
  assert.deepEqual(furnishPlan(preparePlan(JSON.parse(initial))),layout);
  assert.equal(JSON.stringify(input),initial);
  const expected={
    living:["sofa","tv","coffee"],
    kitchen:["sinkCabinet","stove","fridge","counter"],
    bed1:["bed","wardrobe","bedside","bedside"],
    bed2:["dining","chair","chair","chair","chair"],
    bath:["toilet","basin","shower"]
  };
  for(const [id,items] of Object.entries(expected)){
    const placed=layout.filter(item=>item.room_id===id);
    assert.deepEqual(placed.map(item=>item.kind),items,id);
    const floor=zone(plan.floors.find(room=>room.id===id));
    const constraints=furnishingConstraints(plan,[floor]);
    const nav=buildNavigation([floor],floor,constraints.structure,constraints.portals);
    for(const item of placed) assert.ok(permitsFurniture(item,[floor],constraints,placed.filter(p=>p!==item)));
    assert.ok(circulationOpen(nav,placed),id);
  }
});

test("partition axes, door approaches, sills and disconnected passages reject conflicts",()=>{
  const plan=preparePlan(raw());
  const hall=zone(plan.floors.find(r=>r.id==="hall"));
  const living=zone(plan.floors.find(r=>r.id==="living"));
  const constraints=furnishingConstraints(plan,[hall]);
  const door={x:5.13,y:7.75,w:.42,h:.40,height:.46,kind:"bedside"};
  assert.ok(coveredByZones(door,[hall]));
  assert.ok(constraints.portals.some(p=>overlapsWallBox(door,p.box)));
  assert.equal(permitsFurniture(door,[hall],constraints,[]),false);
  const windowBox={x:7.55,y:4.17,w:1.0,h:.40,kind:"wardrobe"};
  const southern=furnishingConstraints(plan,[living]);
  assert.equal(permitsFurniture({...windowBox,height:2},[living],southern,[]),false);
  assert.equal(permitsFurniture({...windowBox,height:.44},[living],southern,[]),true);
  const diagonal={x:3,y:3,along:[Math.SQRT1_2,Math.SQRT1_2],halfAlong:3,halfAcross:.11};
  assert.equal(overlapsWallBox({x:2.8,y:2.8,w:.4,h:.4},diagonal),true);
  assert.equal(overlapsWallBox({x:1.5,y:3,w:.7,h:.3},diagonal),false);

  const space={x:0,y:0,w:4,h:2};
  const nav=buildNavigation([space],space,[],[]);
  nav.entrances=[[],[]];
  nav.nodes.forEach(({x},i)=>{if(x<.55)nav.entrances[0].push(i);if(x>3.45)nav.entrances[1].push(i);});
  assert.equal(circulationOpen(nav,[]),true);
  assert.equal(circulationOpen(nav,[{kind:"coffee",x:1.6,y:0,w:.45,h:1.5}]),false);
});

test("small rooms choose catalogue variants and leave impossible rooms empty",()=>{
  const build=(w,h)=>preparePlan({rooms:[{id:"small",x:0,y:0,w,h,type:"bedroom"}],walls:[]});
  const single=furnishPlan(build(1.56,3)).find(r=>r.kind==="bed");
  assert.deepEqual([single.width,single.depth],[.94,2.06]);
  assert.deepEqual(furnishPlan(build(.86,1.72)),[]);
  assert.deepEqual(furnishPlan(preparePlan({rooms:[{id:"x",x:0,y:0,w:4,h:4,type:"constructor"}]})),[]);
});

test("a calibrated L-shaped space is treated as one room with an open circulation join",()=>{
  const input=samplePlan("L");
  input.source="imported";
  input.import_metadata={scale_status:"calibrated",meters_per_pixel:.028,scale_provenance:"Test",
    spaces:[{id:"L-room",room_ids:input.rooms.map(r=>r.id)}]};
  const plan=preparePlan(freeze(input)), zones=plan.floors.map(zone), pieces=furnishPlan(plan);
  assert.equal(pieces.filter(p=>p.kind==="sofa").length,1);
  assert.ok(viewingPair(pieces.find(p=>p.kind==="sofa"),pieces.find(p=>p.kind==="tv")));
  for(const item of pieces) assert.ok(coveredByZones(item,zones));
  assert.equal(coveredByZones({x:1,y:3.5,w:2,h:1},zones),true);
  assert.equal(coveredByZones({x:5.5,y:3.5,w:2,h:1},zones),false);
});

test("named imported space uses its floor union for viewer-only furnishing",()=>{
  const input=samplePlan("L");
  input.source="imported";
  for(const room of input.rooms) room.type="other";
  input.import_metadata={scale_status:"calibrated",meters_per_pixel:.028,scale_provenance:"Test",
    spaces:[{id:"great-room",name:"GREAT ROOM",room_ids:input.rooms.map(room=>room.id)}]};
  const before=JSON.stringify(input);
  const plan=preparePlan(freeze(input));
  const items=furnishPlan(plan);
  assert.equal(items.filter(item=>item.kind==="sofa").length,1);
  assert.ok(items.every(item=>coveredByZones(item,plan.floors.map(zone))));
  assert.equal(JSON.stringify(input),before);
});

test("overlapping legacy floor zones still produce disjoint furniture footprints",()=>{
  const plan=preparePlan({rooms:[{id:"a",x:0,y:0,w:3.6,h:3.2,type:"bedroom"},
    {id:"b",x:.45,y:.36,w:3.6,h:3.2,type:"living"}]});
  const items=furnishPlan(plan);
  assert.ok(items.some(item=>item.room_id==="a"));
  for(let i=0;i<items.length;i++) for(let j=i+1;j<items.length;j++){
    const a=items[i],b=items[j];
    assert.ok(a.x+a.w<=b.x+1e-6 || b.x+b.w<=a.x+1e-6 || a.y+a.h<=b.y+1e-6 || b.y+b.h<=a.y+1e-6);
  }
});

test("supplied placements retain their footprints and procedural parts fit their envelopes",()=>{
  const input=raw(), plan=preparePlan(freeze(input)), items=furnishPlan(plan);
  for(const source of input.visualization.furniture){
    const rendered=items.find(p=>p.authored && p.kind===source.kind && p.room_id===source.room_id);
    if(source.kind==="bed"){
      const room=zone(plan.floors.find(r=>r.id===source.room_id));
      assert.equal(permitsFurniture(source,[room],furnishingConstraints(plan,[room]),[]),false);
      assert.equal(rendered,undefined);
      assert.ok(items.some(p=>p.kind==="bed" && p.room_id===source.room_id));
      continue;
    }
    for(const key of ["x","y","w","h","height","material"]) assert.equal(rendered[key],source[key]);
  }
  const library=createSurfaceLibrary();
  const finish=palette(plan.design.materials,library);
  const group=new Group();
  for(const item of items){
    buildFurniture(group,[item],plan.height,finish,"moderne");
    const b=new Box3().setFromObject(group), tolerance=.00001;
    assert.ok(!b.isEmpty(),item.kind);
    assert.ok(b.min.x>=item.x-tolerance && b.max.x<=item.x+item.w+tolerance,item.kind);
    assert.ok(b.min.z>=-item.y-item.h-tolerance && b.max.z<=-item.y+tolerance,item.kind);
    assert.ok(b.min.y>=-tolerance && b.max.y<=item.height+tolerance,item.kind);
    for(const mesh of group.children) mesh.geometry.dispose();
    group.clear();
  }
  buildFurniture(group,items,.85,finish,"moderne");
  assert.ok(new Box3().setFromObject(group).max.y<=.85001);
  assert.ok(group.children.length<16);
  disposeTree(group);
  library.dispose();
});
