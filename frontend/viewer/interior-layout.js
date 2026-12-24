import { EPS } from "./geometry.js";

export const roomBounds = room => {
  const [x,,z] = room.position, [width,,depth] = room.size;
  return [x-width/2,-z-depth/2,x+width/2,-z+depth/2];
};

// Clip the wall face against a room's floor rectangle in wall-local metres.
// Probe just inside the finished face, including narrowly inset imported floor zones.
export function wallRoomRuns(wall, floors, side) {
  const n = wall.thickness/2 + .018;
  const origin = [wall.x1+side*n*wall.uy,wall.y1-side*n*wall.ux];
  const axis = [wall.ux,wall.uy];
  const runs = [];
  for (const room of floors) {
    const bounds = roomBounds(room);
    let start = wall.start, end = wall.end;
    for (let i=0; i<2; i++) {
      if (Math.abs(axis[i])<EPS) {
        if (origin[i]<bounds[i]-EPS || origin[i]>bounds[i+2]+EPS) end=start;
      } else {
        const a=(bounds[i]-origin[i])/axis[i], b=(bounds[i+2]-origin[i])/axis[i];
        start=Math.max(start,Math.min(a,b));
        end=Math.min(end,Math.max(a,b));
      }
    }
    if (end-start>EPS) runs.push({start,end,room});
  }
  return runs.sort((a,b)=>a.start-b.start || a.end-b.end);
}

export function finishRuns(plan) {
  return new Map(plan.walls.map(wall=>[
    wall.id,
    new Map([-1,1].map(side=>[side,wallRoomRuns(wall,plan.floors,side)]))
  ]));
}

// Match the vertical bounds of the trim, rather than cutting around high windows.
export function skirtingRuns(wall, run, height) {
  let start=run.start;
  const spans=[];
  const gaps=wall.openings.filter(o=>o.sill<height && o.sill+o.height>0)
    .sort((a,b)=>a.offset-b.offset);
  for (const o of gaps) {
    const end=Math.min(run.end,o.offset);
    if(end-start>EPS) spans.push([start,end]);
    start=Math.max(start,o.offset+o.width);
  }
  if(run.end-start>EPS) spans.push([start,run.end]);
  return spans;
}

export function daylightRatio(plan, room, runs) {
  if(!room) return 0;
  let glass=0;
  for(const wall of plan.walls.filter(w=>w.exterior)){
    const windows=wall.openings.filter(o=>o.kind==="window");
    for(const {start,end,room:adjacent} of [...runs.get(wall.id).values()].flat()){
      if(adjacent!==room) continue;
      for(const opening of windows){
        glass+=Math.max(0,Math.min(end,opening.offset+opening.width)-Math.max(start,opening.offset))*opening.height;
      }
    }
  }
  return Math.min(1,glass / Math.max(1,room.area*.24));
}
