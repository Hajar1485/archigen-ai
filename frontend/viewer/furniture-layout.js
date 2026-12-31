import { roomBounds } from "./interior-layout.js";
import { overlaps } from "./site-geometry.js";

const EPS=1e-6, WALK=.60, GAP=.016;
const forward=[[0,-1],[1,0],[0,1],[-1,0]];
const dimensions={
  bed:[[1.54,2.06,1.0],[.94,2.06,.94]],
  wardrobe:[[1.22,.60,2.04],[.82,.60,1.94]],
  bedside:[[.42,.36,.49]],
  sofa:[[2.02,.88,.83],[1.53,.84,.80]],
  coffee:[[.98,.54,.42],[.64,.48,.41]],
  tv:[[1.35,.38,1.17],[.92,.35,1.11]],
  sinkCabinet:[[.80,.61,1.01],[.61,.61,1.01]],
  stove:[[.60,.62,.91]],
  fridge:[[.64,.68,1.80],[.56,.62,1.54]],
  counter:[[.81,.61,.91],[.45,.61,.91]],
  toilet:[[.40,.71,.78]],
  basin:[[.57,.47,.90],[.42,.40,.87]],
  shower:[[.88,.88,1.97],[.80,.80,1.87]],
  dining:[[1.38,.81,.75],[1.02,.70,.75]],
  chair:[[.45,.49,.87]]
};

function kindOf(room) {
  const aliases={dining_room:"dining",diningroom:"dining","salle à manger":"dining",toilet:"wc",ensuite:"bathroom"};
  return Object.hasOwn(aliases,room.type) ? aliases[room.type] : room.type;
}

const recipes={
  bedroom:["bed","wardrobe","bedside","bedside"],
  living:["sofa","tv","coffee"],
  kitchen:["sinkCabinet","stove","fridge","counter"],
  bathroom:["toilet","basin","shower"], wc:["toilet","basin"],
  dining:["dining","chair","chair","chair","chair"]
};
const backed=new Set(["bed","wardrobe","sofa","tv","sinkCabinet","stove","fridge","counter","toilet","basin","shower"]);
const optionalAccess=new Set(["bedside","coffee","tv"]);
const kitchenUnits=new Set(["sinkCabinet","stove","fridge","counter"]);

function labelledUse(name="") {
  const label=(name ?? "").toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu,"").trim();
  if(/^(?:chambre|bedroom)\b/.test(label)) return "bedroom";
  if(/^(?:great room|living room|sejour|salon)\b/.test(label)) return "living";
  if(/^(?:cuisine|kitchen)\b/.test(label)) return "kitchen";
  if(/^(?:bath(?:room)?|salle de bains?)\b/.test(label)) return "bathroom";
  if(/^(?:wc|toilettes?|powder room)\b/.test(label)) return "wc";
  if(/^(?:dining room|salle a manger)\b/.test(label)) return "dining";
}

const edges=r=>[r.x,r.y,r.x+r.w,r.y+r.h];
const pointInside=(r,x,y)=>x>=r.x-EPS && y>=r.y-EPS && x<=r.x+r.w+EPS && y<=r.y+r.h+EPS;
const centered=(x,y,w,h)=>({x:x-w/2,y:y-h/2,w,h});
const center=r=>[r.x+r.w/2,r.y+r.h/2];
const expand=(r,amount)=>({x:r.x-amount,y:r.y-amount,w:r.w+amount*2,h:r.h+amount*2});

export function coveredByZones(rect,zones) {
  if(zones.some(z=>pointInside(z,rect.x,rect.y) && pointInside(z,rect.x+rect.w,rect.y+rect.h))) return true;
  const [left,bottom,right,top]=edges(rect);
  const cuts=[...new Set([left,right,...zones.flatMap(z=>[z.x,z.x+z.w]).filter(x=>x>left && x<right)])]
    .sort((a,b)=>a-b);
  for(let i=1;i<cuts.length;i++){
    const x=(cuts[i]+cuts[i-1])/2;
    const ranges=zones.filter(z=>x>=z.x && x<=z.x+z.w).map(z=>[z.y,z.y+z.h]).sort((a,b)=>a[0]-b[0]);
    let covered=bottom;
    for(const [a,b] of ranges) if(a<=covered+EPS) covered=Math.max(covered,b);
    if(covered<top-EPS) return false;
  }
  return true;
}

function zonesFor(plan) {
  const rooms=new Map(plan.floors.map(room=>[room.id,room]));
  const used=new Set(), spaces=[];
  function add(group,label) {
    for(const room of group) used.add(room.id);
    const zones=group.map(room=>{
      const [x,y,endX,endY]=roomBounds(room);
      return {x,y,w:endX-x,h:endY-y};
    });
    const type=group.map(kindOf).find(kind=>Object.hasOwn(recipes,kind)) ??
      labelledUse(label) ?? group.map(room=>labelledUse(room.name)).find(Boolean);
    if(type || plan.design.furniture?.some(f=>group.some(room=>room.id===f.room_id))) spaces.push({group,zones,type});
  }
  for(const physical of plan.spaces ?? []){
    const group=physical.room_ids.map(id=>rooms.get(id)).filter(r=>r && !used.has(r.id));
    const uses=new Set(group.map(kindOf).filter(kind=>Object.hasOwn(recipes,kind)));
    if(group.length && uses.size<=1) add(group,physical.name);
  }
  for(const room of rooms.values()) if(!used.has(room.id)) add([room]);
  return spaces;
}

// Wall-oriented rectangles also cover bevel-free clearance around diagonal walls.
function wallBox(wall,start,end,low,high) {
  const s=(start+end)/2,n=(low+high)/2;
  return {x:wall.x1+s*wall.ux+n*wall.uy,y:wall.y1+s*wall.uy-n*wall.ux,
    along:[wall.ux,wall.uy],halfAlong:(end-start)/2,halfAcross:(high-low)/2};
}

export function overlapsWallBox(rect,box) {
  const dx=rect.x+rect.w/2-box.x,dy=rect.y+rect.h/2-box.y, [ux,uy]=box.along;
  const w=rect.w/2,h=rect.h/2,a=box.halfAlong,b=box.halfAcross;
  return Math.abs(dx)<w+a*Math.abs(ux)+b*Math.abs(uy)-EPS &&
    Math.abs(dy)<h+a*Math.abs(uy)+b*Math.abs(ux)-EPS &&
    Math.abs(dx*ux+dy*uy)<a+w*Math.abs(ux)+h*Math.abs(uy)-EPS &&
    Math.abs(dx*uy-dy*ux)<b+w*Math.abs(uy)+h*Math.abs(ux)-EPS;
}

export function furnishingConstraints(plan,zones) {
  const structure=[], portals=[], windows=[];
  for(const wall of plan.walls){
    const half=wall.thickness/2;
    const wallArea=wallBox(wall,wall.start-.012,wall.end+.012,-half-.016,half+.016);
    if(zones.some(r=>overlapsWallBox(expand(r,1.5),wallArea))) structure.push(wallArea);
    for(const o of wall.openings){
      const end=o.offset+o.width;
      if(o.kind==="window"){
        const box=wallBox(wall,o.offset-.07,end+.07,-half-.55,half+.55);
        windows.push({box,sill:o.sill});
        continue;
      }
      const sliding=plan.design.doors?.[o.id]?.operation==="sliding";
      const depth=o.kind==="door" && !sliding ? Math.max(.72,o.width+.12) : .72;
      portals.push({box:wallBox(wall,o.offset-.12,end+.12,-half-depth,half+depth)});
    }
  }
  return {structure,portals,windows};
}

export function buildNavigation(zones,bounds,structure,portals) {
  const step=Math.max(.18,Math.sqrt(bounds.w*bounds.h/2200),bounds.w/150,bounds.h/150);
  const cols=Math.ceil(bounds.w/step), rows=Math.ceil(bounds.h/step), nodes=[];
  const grid=new Int32Array(cols*rows).fill(-1);
  for(let j=0;j<rows;j++) for(let i=0;i<cols;i++){
    const x=bounds.x+(i+.5)*step,y=bounds.y+(j+.5)*step;
    const rect=centered(x,y,WALK,WALK);
    if(coveredByZones(rect,zones) && !structure.some(box=>overlapsWallBox(rect,box))){
      const id=nodes.length;
      grid[j*cols+i]=id;
      const neighbors=[];
      for(const index of [i>0?j*cols+i-1:-1,j>0?(j-1)*cols+i:-1]){
        const previous=grid[index];
        if(previous===undefined || previous<0) continue;
        const old=nodes[previous];
        const swept={x:Math.min(rect.x,old.rect.x),y:Math.min(rect.y,old.rect.y),
          w:WALK+Math.abs(x-old.x),h:WALK+Math.abs(y-old.y)};
        if(!coveredByZones(swept,zones) || structure.some(box=>overlapsWallBox(swept,box))) continue;
        neighbors.push(previous);old.neighbors.push(id);
      }
      nodes.push({x,y,rect,neighbors});
    }
  }
  const entrances=portals.map(({box})=>nodes.flatMap((n,i)=>
    overlapsWallBox(centered(n.x,n.y,.035,.035),box)?[i]:[])).filter(ids=>ids.length);
  return {nodes,entrances};
}

function accessZones(item) {
  if(optionalAccess.has(item.kind)) return [];
  const [x,y]=center(item), [fx,fy]=forward[item.turn];
  const depth=item.depth, width=item.width, distance=.43;
  const zone=(i,j,w,h)=>centered(x+fx*i+fy*j,y+fy*i-fx*j,fx?h:w,fx?w:h);
  const front=zone(depth/2+distance,0,Math.max(width,.34),.33);
  if(item.kind==="bed" || item.kind==="chair"){
    return [front,...[-1,1].map(side=>zone(0,side*(width/2+distance),.33,depth))];
  }
  if(item.kind==="dining" || item.kind==="table") return [front,zone(-depth/2-distance,0,width,.33),
    ...[-1,1].map(side=>zone(0,side*(width/2+distance),.33,depth))];
  return [front];
}

export function circulationOpen({nodes,entrances},items,blockers=[]) {
  const accessible=items.map(accessZones).filter(zones=>zones.length);
  if(!nodes.length) return !accessible.length;
  const obstacles=[...items,...blockers];
  const status=new Uint8Array(nodes.length);
  for(let i=0;i<nodes.length;i++){
    if(obstacles.some(item=>overlaps(nodes[i].rect,item))) status[i]=1;
  }
  const requirements=[...entrances,...accessible.map(zones=>nodes.flatMap(({x,y},i)=>
    !status[i] && zones.some(z=>pointInside(z,x,y))?[i]:[]))];
  if(requirements.some(ids=>!ids.length)) return false;
  if(!requirements.length) return status.includes(0);
  for(const start of requirements[0]){
    if(status[start]) continue;
    const visited=new Uint8Array(nodes.length), queue=[start];
    visited[start]=1;
    for(let i=0;i<queue.length;i++){
      for(const next of nodes[queue[i]].neighbors){
        if(!visited[next] && !status[next]){visited[next]=1;queue.push(next);}
      }
    }
    if(requirements.every(ids=>ids.some(id=>visited[id]))) return true;
  }
  return false;
}

export function permitsFurniture(candidate,zones,constraints,items) {
  return coveredByZones(candidate,zones) &&
    !constraints.structure.some(box=>overlapsWallBox(candidate,box)) &&
    !constraints.portals.some(({box})=>overlapsWallBox(candidate,box)) &&
    !constraints.windows.some(({box,sill})=>(candidate.height>sill-.035 || candidate.kind==="stove") && overlapsWallBox(candidate,box)) &&
    !items.some(item=>overlaps(expand(candidate,GAP),item));
}

function wallDistance(item,zones) {
  const [x,y]=center(item),[fx,fy]=forward[item.turn];
  const edge=item.depth/2;
  for(const depth of [.07,.18,.35,.60]){
    const bx=x-fx*(edge+depth),by=y-fy*(edge+depth);
    if(!zones.some(r=>pointInside(r,bx,by))) return depth;
  }
  return 1.3;
}

function makeItem(kind,width,depth,height,x,y,turn,extra={}) {
  return {...centered(x,y,turn%2?depth:width,turn%2?width:depth),kind,width,depth,height,turn,...extra};
}

function candidateGrid(kind,variant,zones,bounds,structure) {
  const [width,depth,height]=variant, result=[];
  const spacing=Math.max(.24,Math.sqrt(bounds.w*bounds.h/750),bounds.w/60,bounds.h/60);
  for(let turn=0;turn<4;turn++){
    const [w,h]=turn%2?[depth,width]:[width,depth];
    const values=(offset,size,inner,dimension)=>{
      const start=offset+inner/2+.037,end=offset+size-inner/2-.037;
      if(end<start-EPS)return [];
      const axis=dimension?"y":"x", length=dimension?"h":"w";
      const positions=[start,end,(start+end)/2];
      for(const zone of zones){
        positions.push(zone[axis]+inner/2+.037,zone[axis]+zone[length]-inner/2-.037);
      }
      for(const wall of structure){
        if(Math.abs(wall.along[dimension])>EPS) continue;
        const setback=wall.halfAcross+inner/2+.022;
        positions.push(wall[axis]-setback,wall[axis]+setback);
      }
      for(let i=start+spacing;i<end;i+=spacing) positions.push(i);
      return [...new Set(positions.filter(p=>p>=start-EPS && p<=end+EPS).map(p=>Math.round(p*1e6)/1e6))].sort((a,b)=>a-b);
    };
    for(const x of values(bounds.x,bounds.w,w,0)) for(const y of values(bounds.y,bounds.h,h,1)){
      const item=makeItem(kind,width,depth,height,x,y,turn);
      const back=wallDistance(item,zones);
      if(!backed.has(kind) || back<=.35) result.push(item);
    }
  }
  return result;
}

function paired(kind,variant,items) {
  const [width,depth,height]=variant;
  const anchor=items.find(item=>item.kind===({bedside:"bed",coffee:"sofa",chair:"dining"})[kind]);
  if(!anchor) return [];
  const [x,y]=center(anchor),[fx,fy]=forward[anchor.turn],rx=fy,ry=-fx;
  const place=(front,side,turn=anchor.turn)=>makeItem(kind,width,depth,height,
    x+fx*front+rx*side,y+fy*front+ry*side,turn);
  if(kind==="bedside") return [-1,1].map(side=>place(-anchor.depth/2+depth/2+.05,
    side*((anchor.width+width)/2+.055)));
  if(kind==="coffee") return [.54,.47,.65].flatMap(gap=>[0,-.35,.35].map(offset=>
    place((anchor.depth+depth)/2+gap,offset)));
  // Chair fronts face the table. Leave space on the other side for approach.
  const away=(anchor.width+depth)/2+.046;
  return [-1,1].flatMap(side=>[-.29,.29].map(front=>place(front,side*away,(anchor.turn+(side===1?1:3))%4)))
    .concat([place((anchor.depth+depth)/2+.047,0,(anchor.turn+2)%4),
      place(-(anchor.depth+depth)/2-.047,0,anchor.turn)]);
}

function alignedKitchen(kind,[width,depth,height],items) {
  return items.filter(item=>kitchenUnits.has(item.kind)).flatMap(anchor=>{
    const [x,y]=center(anchor), [fx,fy]=forward[anchor.turn];
    const difference=(depth-anchor.depth)/2;
    return [-1,1].map(side=>{
      const along=side*((width+anchor.width)/2+GAP+.004);
      return makeItem(kind,width,depth,height,x+fx*difference+fy*along,y+fy*difference-fx*along,anchor.turn);
    });
  });
}

export function viewingPair(sofa,tv) {
  const [sx,sy]=center(sofa), [x,y]=center(tv), [fx,fy]=forward[sofa.turn];
  const ahead=(x-sx)*fx+(y-sy)*fy;
  const across=Math.abs((x-sx)*fy-(y-sy)*fx);
  return tv.turn===(sofa.turn+2)%4 && ahead>=1.35 && ahead<=6.2 && across<=Math.max(.65,ahead*.42);
}

function score(item,zones,bounds,items) {
  const [x,y]=center(item),[midX,midY]=center(bounds);
  let value=backed.has(item.kind)?wallDistance(item,zones)*8:Math.hypot(x-midX,y-midY);
  if(item.kind==="bed") value+=Math.abs(item.turn%2?y-midY:x-midX)*1.70;
  if(item.kind==="tv"){
    const sofa=items.find(f=>f.kind==="sofa");
    if(sofa){
      const [sx,sy]=center(sofa), [fx,fy]=forward[sofa.turn];
      const ahead=(x-sx)*fx+(y-sy)*fy, cross=Math.abs((x-sx)*fy-(y-sy)*fx);
      value+=cross*3+Math.abs(ahead-2.65)*.75;
    }
  }
  if(kitchenUnits.has(item.kind)){
    const bases=items.filter(f=>kitchenUnits.has(f.kind));
    if(bases.length) value+=Math.min(...bases.map(base=>{
      const [bx,by]=center(base);
      const [fx,fy]=forward[item.turn];
      const back=Math.abs((x-bx)*fx+(y-by)*fy-(item.depth-base.depth)/2);
      const gap=Math.abs((x-bx)*fy-(y-by)*fx)-(item.width+base.width)/2;
      const aligned=item.turn===base.turn && back<.055 && gap>=0;
      return aligned ? Math.min(gap,.9)*5 : Math.hypot(x-bx,y-by)*1.1+2.6;
    }));
    if(item.kind==="fridge"){
      const stove=bases.find(base=>base.kind==="stove" && base.turn===item.turn);
      if(stove){
        const [sx,sy]=center(stove), [fx,fy]=forward[item.turn];
        const gap=Math.abs((x-sx)*fy-(y-sy)*fx)-(item.width+stove.width)/2;
        if(Math.abs((x-sx)*fx+(y-sy)*fy)<.18 && gap>=0) value+=Math.max(0,.61-gap)*15;
      }
    }
  }
  return value;
}

export function livingRugs(plan,placements,cap) {
  const rugs=[];
  for(const {group,zones,type} of zonesFor(plan)){
    if(type!=="living") continue;
    const sofa=placements.find(item=>item.kind==="sofa" && item.height<=cap && group.some(room=>room.id===item.room_id));
    if(!sofa) continue;
    const constraints=furnishingConstraints(plan,zones);
    const [x,y]=center(sofa),[fx,fy]=forward[sofa.turn];
    const options=[[sofa.width+.16,1.46],[1.52,1.14],[1.20,.86]];
    for(const [width,depth] of options){
      const distance=sofa.depth/2+depth/2-.14;
      const rug=makeItem("rug",width,depth,.006,x+fx*distance,y+fy*distance,sofa.turn);
      if(permitsFurniture(rug,zones,constraints,[])){
        rugs.push(rug);
        break;
      }
    }
  }
  return rugs;
}

export function furnishPlan(plan) {
  const result=[];
  for(const {group,zones,type} of zonesFor(plan)){
    const roomIds=new Set(group.map(r=>r.id));
    const bounds={x:Math.min(...zones.map(r=>r.x)),y:Math.min(...zones.map(r=>r.y)),w:0,h:0};
    bounds.w=Math.max(...zones.map(r=>r.x+r.w))-bounds.x;
    bounds.h=Math.max(...zones.map(r=>r.y+r.h))-bounds.y;
    const constraints=furnishingConstraints(plan,zones), items=[];
    const neighbors=result.filter(item=>zones.some(rect=>overlaps(expand(rect,GAP),item)));
    const nav=buildNavigation(zones,bounds,constraints.structure,constraints.portals);
    for(const f of plan.design.furniture ?? []){
      if(!roomIds.has(f.room_id) || f.height>plan.height) continue;
      const supplied={...f,width:f.w,depth:f.h,turn:0,authored:true};
      if(!permitsFurniture(supplied,zones,constraints,[...items,...neighbors])) continue;
      const reverse={...supplied,turn:2};
      items.push(circulationOpen(nav,[...items,supplied],neighbors) ? supplied : reverse);
    }
    const media=type==="living" ? dimensions.tv.flatMap(variant=>candidateGrid("tv",variant,zones,bounds,constraints.structure))
      .filter(candidate=>permitsFurniture(candidate,zones,constraints,[...items,...neighbors])) : [];
    for(const kind of recipes[type] ?? []){
      if(items.some(item=>item.kind===kind) && kind!=="bedside" && kind!=="chair") continue;
      if(kind==="dining" && items.some(item=>item.kind==="table")) continue;
      for(const variant of dimensions[kind]){
        if(variant[2]>plan.height-.035) continue;
        const related=["bedside","coffee","chair"].includes(kind);
        const sofa=items.find(item=>item.kind==="sofa");
        const grid=related ? paired(kind,variant,items) : candidateGrid(kind,variant,zones,bounds,constraints.structure);
        const candidates=(kitchenUnits.has(kind) ? [...alignedKitchen(kind,variant,items),...grid] : grid)
          .filter(item=>permitsFurniture(item,zones,constraints,[...items,...neighbors]) &&
            (kind!=="tv" || Boolean(sofa && viewingPair(sofa,item))));
        if(!related){
          const ranked=candidates.map(item=>({
            item, rank:score(item,zones,bounds,items)+
              (kind==="sofa" && !media.some(tv=>viewingPair(item,tv)) ? 10 : 0)
          }));
          ranked.sort((a,b)=>a.rank-b.rank);
          candidates.splice(0,candidates.length,...ranked.map(entry=>entry.item));
        }
        const accepted=candidates.slice(0,64).find(candidate=>circulationOpen(nav,[...items,candidate],neighbors));
        if(accepted){items.push({...accepted,room_id:group[0].id});break;}
      }
    }
    result.push(...items);
  }
  return result;
}
