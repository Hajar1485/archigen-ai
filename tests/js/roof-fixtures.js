export const contours={
  rectangle:[[0,0],[12,0],[12,8],[0,8]],
  L:[[0,0],[12,0],[12,4],[6,4],[6,9],[0,9]],
  T:[[0,5],[5,5],[5,0],[9,0],[9,5],[14,5],[14,9],[0,9]],
  U:[[0,0],[4,0],[4,6],[9,6],[9,0],[13,0],[13,10],[0,10]],
  stepped:[[0,0],[14,0],[14,4],[10,4],[10,7],[6,7],[6,10],[0,10]]
};

export function samplePlan(key){
  const ring=contours[key], rooms=[];
  const levels=[...new Set(ring.map(p=>p[1]))].sort((a,b)=>a-b);
  for(let i=0;i<levels.length-1;i++){
    const y=levels[i],h=levels[i+1]-y;
    const xs=ring.flatMap((p,k)=>{
      const q=ring[(k+1)%ring.length];
      return (p[1]>y+h/2)!==(q[1]>y+h/2)?[p[0]]:[];
    }).sort((a,b)=>a-b);
    for(let k=0;k<xs.length;k+=2) rooms.push({id:"r"+rooms.length,x:xs[k],y,w:xs[k+1]-xs[k],h,type:"living"});
  }
  const walls=ring.map(([x1,y1],i)=>{
    const [x2,y2]=ring[(i+1)%ring.length],mx=(x1+x2)/2,my=(y1+y2)/2;
    const adjacent=rooms.filter(r=>mx>=r.x && mx<=r.x+r.w && my>=r.y && my<=r.y+r.h);
    return {id:"w"+i,x1,y1,x2,y2,thickness:.2,exterior:true,adjacent_room_ids:adjacent.map(r=>r.id)};
  });
  return {unit:"m",wall_height:2.85,rooms,walls,openings:walls.map((w,i)=>({
    id:"o"+i,wall_id:w.id,kind:i?"window":"door",width:1.15,offset:(Math.hypot(w.x2-w.x1,w.y2-w.y1)-1.15)/2,
    sill:i?.9:0,height:i?1.12:2.10
  }))};
}
