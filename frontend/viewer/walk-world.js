import { footprint, inside } from "./footprint.js";
import { roomBounds } from "./interior-layout.js";
import { doorDimensions } from "./geometry.js";

export const WALK_RADIUS=.19;
export const WALK_SPEED=1.35;
const MAX_STEP=.045;
const DOOR_STANDOFF=.075;
const INDEX_REACH=WALK_RADIUS+DOOR_STANDOFF;
const doorStandoff=angle=>DOOR_STANDOFF*Math.max(0,1-Math.abs(angle)/.23);
const circle=Array.from({length:8},(_,i)=>[Math.cos(i*Math.PI/4),Math.sin(i*Math.PI/4)]);
const clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));
const inRect=(p,r)=>p.x>=r[0]-1e-6 && p.y>=r[1]-1e-6 && p.x<=r[2]+1e-6 && p.y<=r[3]+1e-6;
const rectOf=r=>[r.x,r.y,r.x+r.w,r.y+r.h];

function box(x,y,ux,uy,along,across) {return {x,y,ux,uy,along,across};}
function axisBox(r) {return box(r.x+r.w/2,r.y+r.h/2,1,0,r.w/2,r.h/2);}
function wallPoint(wall,s,n=0) {
  return {x:wall.x1+s*wall.ux+n*wall.uy,y:wall.y1+s*wall.uy-n*wall.ux};
}
function wallBox(wall,a,b,depth=wall.thickness/2) {
  const p=wallPoint(wall,(a+b)/2);
  return box(p.x,p.y,wall.ux,wall.uy,(b-a)/2,depth);
}
function circleHits(p,r,b) {
  const dx=p.x-b.x,dy=p.y-b.y;
  if(Math.abs(dx)>b.along+b.across+r || Math.abs(dy)>b.along+b.across+r) return false;
  const s=Math.max(0,Math.abs(dx*b.ux+dy*b.uy)-b.along);
  const n=Math.max(0,Math.abs(dx*b.uy-dy*b.ux)-b.across);
  return s*s+n*n<r*r;
}
function indexBoxes(boxes) {
  if(boxes.length<12) return ()=>boxes;
  const step=1.5, cells=new Map();
  if(boxes.some(b=>b.along+b.across>30)) return ()=>boxes;
  const empty=[];
  for(const b of boxes){
    const x=Math.abs(b.ux)*b.along+Math.abs(b.uy)*b.across+INDEX_REACH;
    const y=Math.abs(b.uy)*b.along+Math.abs(b.ux)*b.across+INDEX_REACH;
    for(let row=Math.floor((b.y-y)/step);row<=Math.floor((b.y+y)/step);row++){
      for(let col=Math.floor((b.x-x)/step);col<=Math.floor((b.x+x)/step);col++){
        const key=col+","+row;
        if(!cells.has(key)) cells.set(key,[]);
        cells.get(key).push(b);
      }
    }
  }
  return (p,r=0)=>r>INDEX_REACH?boxes:cells.get(Math.floor(p.x/step)+","+Math.floor(p.y/step)) ?? empty;
}

function boxesOverlap(a,b) {
  const extent=(r,x,y)=>r.along*Math.abs(x*r.ux+y*r.uy)+r.across*Math.abs(x*r.uy-y*r.ux);
  return [[a.ux,a.uy],[-a.uy,a.ux],[b.ux,b.uy],[-b.uy,b.ux]].every(([x,y])=>
    Math.abs((a.x-b.x)*x+(a.y-b.y)*y)<extent(a,x,y)+extent(b,x,y)-1e-5);
}
function insideBox(p,b) {
  const dx=p.x-b.x,dy=p.y-b.y;
  return Math.abs(dx*b.ux+dy*b.uy)<=b.along+1e-6 && Math.abs(dx*b.uy-dy*b.ux)<=b.across+1e-6;
}

export function walkingRooms(plan) {
  const used=new Set(), rooms=[], index=new Map(plan.floors.map(f=>[f.id,f]));
  function add(key,name,floors){
    if(!floors.length) return;
    floors.forEach(floor=>used.add(floor.id));
    rooms.push({id:key,name:name || floors[0].name,area:floors.reduce((sum,r)=>sum+r.area,0),
      floors,zones:floors.map(roomBounds)});
  }
  for(const space of plan.spaces ?? []){
    add("space:"+space.id,space.name,space.room_ids.map(id=>index.get(id)).filter(f=>f && !used.has(f.id)));
  }
  for(const floor of plan.floors) if(!used.has(floor.id)) add("room:"+floor.id,floor.name,[floor]);
  return rooms;
}

export function createWalkWorld(plan,layout,furniture) {
  const eye=Math.min(1.62,plan.height-.15), rooms=walkingRooms(plan);
  const zones=rooms.flatMap(r=>r.zones), doors=new Map(), bridges=[], walls=[];
  const outer=footprint(plan), building=rectOf(layout.building), plot=rectOf(layout.plot);
  const furnitureBoxes=furniture.map(item=>({...axisBox(item),height:item.height}));
  let solidFurniture=[], furnitureNear=indexBoxes(solidFurniture);
  const siteObjects=[...layout.objects.map(axisBox),...layout.plants.filter(p=>p.kind!=="shrub").map(p=>
    box(p.x,p.y,1,0,p.radius*.18,p.radius*.18))];
  let outdoors=false, furnished=false;
  const inRoom=p=>zones.some(z=>inRect(p,z));
  const onLand=p=>inRect(p,plot) && !(outer ? inside(outer,p.x,p.y) : inRect(p,building));
  const roomAt=p=>rooms.find(room=>room.zones.some(z=>inRect(p,z)));

  for(const wall of plan.walls){
    const openings=[];
    for(const o of wall.openings){
      if(o.kind==="window" || o.sill>.075 || o.sill+o.height<eye+.11) continue;
      const dimensions=doorDimensions(plan,wall,o);
      const trim=o.kind==="door"?dimensions.trim:Math.min(.014,dimensions.trim*.5);
      const a=o.offset+trim,b=o.offset+o.width-trim;
      if(b-a<=2*WALK_RADIUS+.005) continue;
      const path=wallBox(wall,a,b,wall.thickness/2+.14);
      openings.push([a,b]);bridges.push(path);
      if(o.kind==="door"){
        const {fromEnd,thickness,operation}=dimensions;
        const hinge=wallPoint(wall,fromEnd?b:a);
        doors.set(o.id,{id:o.id,wall,opening:o,path,hinge,width:b-a,thickness,operation,
          direction:fromEnd?-1:1,angle:0,target:0});
      }
    }
    let cursor=wall.start;
    for(const [a,b] of openings.sort((a,b)=>a[0]-b[0])){
      if(a>cursor) walls.push({...wallBox(wall,cursor,a),wallId:wall.id});
      cursor=Math.max(cursor,b);
    }
    if(cursor<wall.end) walls.push({...wallBox(wall,cursor,wall.end),wallId:wall.id});
  }

  function leaf(door,angle=door.angle,inset=0) {
    const {wall,hinge,direction,width,thickness}=door;
    const cos=Math.cos(angle),sin=Math.sin(angle);
    const ux=(wall.ux*cos-wall.uy*sin)*direction, uy=(wall.ux*sin+wall.uy*cos)*direction;
    return box(hinge.x+ux*width/2,hinge.y+uy*width/2,ux,uy,width/2-inset,thickness/2+.025);
  }
  const wallsNear=indexBoxes(walls), siteNear=indexBoxes(siteObjects), bridgesNear=indexBoxes(bridges);
  for(const door of doors.values()) door.collision=leaf(door);
  function walkable(p) {
    return inRoom(p) || (outdoors && onLand(p)) || bridgesNear(p).some(b=>insideBox(p,b));
  }
  function valid(p,r=WALK_RADIUS){
    if(eye<.95 || wallsNear(p,r).some(b=>circleHits(p,r,b)) ||
      (furnished && furnitureNear(p,r).some(b=>circleHits(p,r,b))) ||
      (outdoors && siteNear(p,r).some(b=>circleHits(p,r,b))) || !walkable(p)) return false;
    for(const door of doors.values()){
      if(circleHits(p,r+doorStandoff(door.angle),door.collision)) return false;
    }
    const edge={x:p.x,y:p.y};
    for(const [x,y] of circle){
      edge.x=p.x+x*r; edge.y=p.y+y*r;
      if(!walkable(edge)) return false;
    }
    return true;
  }
  function move(position,dx,dy){
    let p=position;
    const steps=Math.max(1,Math.ceil(Math.hypot(dx,dy)/MAX_STEP));
    dx/=steps;dy/=steps;
    for(let i=0;i<steps;i++){
      const next={x:p.x+dx,y:p.y+dy};
      if(valid(next)){p=next;continue;}
      const slideX={x:next.x,y:p.y};
      if(dx && valid(slideX)) p=slideX;
      const slideY={x:p.x,y:next.y};
      if(dy && valid(slideY)) p=slideY;
    }
    return p;
  }
  function swingClear(door,angle,visitor){
    const moving=leaf(door,angle,.035);
    return !circleHits(visitor,WALK_RADIUS+doorStandoff(angle),leaf(door,angle)) &&
      !walls.some(w=>w.wallId!==door.wall.id && boxesOverlap(w,moving)) &&
      !(furnished && solidFurniture.some(b=>boxesOverlap(b,moving))) &&
      !(outdoors && siteObjects.some(b=>boxesOverlap(b,moving))) &&
      ![...doors.values()].some(other=>other!==door && boxesOverlap(leaf(other,other.angle,.015),moving));
  }
  function toggle(door,visitor) {
    if(!door || door.operation==="sliding") return false;
    const from=door.angle;
    const mid=door.path;
    const side=(visitor.x-mid.x)*door.wall.uy-(visitor.y-mid.y)*door.wall.ux;
    const away=(side>=0?1:-1)*door.direction*Math.PI/2;
    const targets=door.target!==0?[0]:[away,-away];
    const target=targets.find(angle=>Array.from({length:28},(_,i)=>from+(angle-from)*(i+1)/28)
      .every(sample=>swingClear(door,sample,visitor)));
    if(target===undefined) return false;
    door.target=target;
    return true;
  }
  function advanceDoors(seconds,visitor){
    let changed=false;
    for(const door of doors.values()){
      const delta=door.target-door.angle;
      if(Math.abs(delta)<1e-5) continue;
      const angle=door.angle+clamp(delta,-seconds*Math.PI*1.65,seconds*Math.PI*1.65);
      if(!swingClear(door,angle,visitor)) continue;
      door.angle=angle;door.collision=leaf(door);changed=true;
    }
    return changed;
  }
  function nearby(position,yaw) {
    let best, distance=1.72;
    for(const door of doors.values()){
      const dx=door.path.x-position.x,dy=door.path.y-position.y;
      const d=Math.hypot(dx,dy);
      if(d<distance && dx*Math.sin(yaw)+dy*Math.cos(yaw)>d*.32){
        // Reject doors behind a different wall or a blocking piece of furniture.
        const hidden=Array.from({length:5},(_,i)=>({
          x:position.x+dx*(i+1)/6,y:position.y+dy*(i+1)/6
        })).some(p=>wallsNear(p).some(w=>w.wallId!==door.wall.id && insideBox(p,w)) ||
          (furnished && furnitureNear(p).some(r=>insideBox(p,r))));
        if(!hidden){best=door;distance=d;}
      }
    }
    return best;
  }
  function entryPose(){
    if(!outdoors) return null;
    for(const door of doors.values()){
      const {wall,opening:o}=door;
      if(!wall.exterior || door.operation==="sliding") continue;
      const s=o.offset+o.width/2;
      for(const sign of [-1,1]){
        if(!inRoom(wallPoint(wall,s,-sign*(wall.thickness/2+.28)))) continue;
        for(const distance of [1.55,1.15,.82,.50]){
          const p=wallPoint(wall,s,sign*(wall.thickness/2+distance));
          if(onLand(p) && valid(p)) return {...p,yaw:Math.atan2(-sign*wall.uy,sign*wall.ux)};
        }
      }
    }
    return null;
  }
  function roomPose(roomId){
    const candidates=roomId?rooms.filter(r=>r.id===roomId):[...rooms].sort((a,b)=>b.area-a.area);
    for(const room of candidates){
      for(const [x,y,X,Y] of [...room.zones].sort((a,b)=>(b[2]-b[0])*(b[3]-b[1])-(a[2]-a[0])*(a[3]-a[1]))){
        for(const ratio of [.5,.27,.73,.11,.89]){
          for(const other of [.5,.27,.73,.11,.89]){
            const p={x:x+(X-x)*ratio,y:y+(Y-y)*other};
            if(!valid(p)) continue;
            let yaw=0, reach=-1;
            for(let i=0;i<8;i++){
              const angle=i*Math.PI/4,q=move(p,Math.sin(angle)*1.16,Math.cos(angle)*1.16);
              const length=Math.hypot(q.x-p.x,q.y-p.y);
              if(length>reach){reach=length;yaw=angle;}
            }
            return {...p,yaw};
          }
        }
      }
    }
    return null;
  }
  return {rooms,doors,eye,roomAt,valid,move,toggle,nearby,advanceDoors,entryPose,roomPose,
    level:p=>outdoors && !inRoom(p) && onLand(p)?layout.elevation:0,
    configure(environment,visibleFurniture,cap=plan.height){
      outdoors=environment;furnished=visibleFurniture;
      solidFurniture=furnitureBoxes.filter(item=>item.height<=cap);
      furnitureNear=indexBoxes(solidFurniture);
    }};
}
