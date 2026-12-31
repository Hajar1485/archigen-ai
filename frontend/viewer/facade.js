import {boxOnWall} from "./geometry.js";
import {overlaps} from "./site-geometry.js";

const contains=(a,b)=>b.x>=a.x-1e-6 && b.y>=a.y-1e-6 && b.x+b.w<=a.x+a.w+1e-6 && b.y+b.h<=a.y+a.h+1e-6;

export function facadeDetails(group,plan,cap,style,layout,box,mat) {
  const barriers=[...layout.objects,...layout.plants.map(p=>({x:p.x-p.radius,y:p.y-p.radius,w:2*p.radius,h:2*p.radius}))];
  for(const wall of plan.walls.filter(w=>w.exterior && (w.ux===0 || w.uy===0))){
    const room=plan.floors.find(r=>wall.adjacent_room_ids?.includes(r.id));
    if(!room) continue;
    const normal=Math.sign((wall.x1-room.position[0])*wall.uy+(-wall.y1-room.position[2])*wall.ux);
    if(!normal) continue;
    function detail(a,b,low,high,depth,material,pathOnly=false){
      if(a<wall.start || b>wall.end || high>cap || high<=low) return;
      const shape=boxOnWall(wall,a,b,low,high,depth);
      const offset=normal*(wall.thickness+depth)/2;
      shape.position[0]+=offset*wall.uy;shape.position[2]+=offset*wall.ux;
      const width=Math.abs(wall.ux)*(b-a)+Math.abs(wall.uy)*depth;
      const length=Math.abs(wall.uy)*(b-a)+Math.abs(wall.ux)*depth;
      const rect={x:shape.position[0]-width/2,y:-shape.position[2]-length/2,w:width,h:length};
      if(!contains(layout.plot,rect) || barriers.some(o=>overlaps(o,rect))) return;
      if(plan.walls.some(w=>w!==wall && overlaps(rect,{x:Math.min(w.x1,w.x2)-w.thickness/2,
        y:Math.min(w.y1,w.y2)-w.thickness/2,w:Math.abs(w.x1-w.x2)+w.thickness,h:Math.abs(w.y1-w.y2)+w.thickness}))) return;
      if(pathOnly && !layout.paths.some(path=>contains(path,rect))) return;
      box(group,shape.position,shape.size,material,shape.angle).userData={wallId:wall.id,illustrative:true};
    }
    const trim=mat(null,style.trim,false,style.accent);
    for(const o of wall.openings){
      const a=o.offset,b=a+o.width,top=o.sill+o.height,band=style.canopy ? .075 : .035;
      if(o.kind==="opening" || wall.openings.some(other=>other!==o && other.offset<b+band && other.offset+other.width>a-band)) continue;
      detail(a-band,a,o.sill,top,.046,trim);
      detail(b,b+band,o.sill,top,.046,trim);
      detail(a-band,b+band,top,top+band,.052,trim);
      if(o.kind==="window" && o.sill>=.033) detail(a-band,b+band,o.sill-.033,o.sill,.064,
        mat(null,"limestone",false,style.accent));
      if(o.kind==="door" && o.sill===0 && style.canopy && top>1.95){
        detail(a-.08,b+.08,top+.10,top+.20,style.canopy,trim,true);
        const rise=-layout.elevation-.012;
        if(rise>.07 && rise<=.36){
          const count=Math.ceil(rise/.18);
          for(let i=0;i<count;i++) detail(a,b,-rise+i*rise/count,-rise+(i+1)*rise/count,
            (count-i)*.30,mat(null,"paver"),true);
        }
      }
    }
  }
}
