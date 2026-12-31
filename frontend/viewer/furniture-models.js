// Component coordinates are centred on the measured footprint. +Z is the front.
export function furnitureParts(item, p, m) {
  const w=item.width,d=item.depth,h=item.height;
  const {box,sphere,cylinder}=p;
  const panel=(x,y,z,W,H,D,mat=m.wood,r=.008)=>box(x,y,z,W,H,D,mat,r);
  const handle=(x,y,z,length=.10)=>box(x,y,z,length,.016,.02,m.hardware,.005);
  const feet=(width,depth,height=.12)=>{
    for(const x of [-width*.39,width*.39]) for(const z of [-depth*.37,depth*.37]){
      cylinder(x,height/2,z,.022,height,m.hardware);
    }
  };
  function closedCase(top, surface=m.wood) {
    panel(0,top/2,-.008,w,top,d-.031,surface);
  }
  function cupboard(y,height,z=d/2-.025,material=m.wood,doors=2) {
    const panelWidth=w/doors-.014;
    for(let i=0;i<doors;i++){
      const x=w*((i+.5)/doors-.5);
      panel(x,y,z,panelWidth,height,.025,material);
      handle(x,y+height*.28,z+.017,Math.min(.11,panelWidth*.36));
    }
  }

  switch(item.kind){
    case "bed": {
      const base=h*.40,mattress=h*.20;
      feet(w,d,.085);
      box(0,base*.55,0,w,base*.82,d,m.wood,.026);
      box(0,base+mattress/2,.017,w-.055,mattress,d-.08,m.linen,.04);
      const coverDepth=d*.65, coverY=base+mattress+.014;
      box(0,coverY,d*.13,w-.036,.047,coverDepth,m.fabric,.022);
      box(0,coverY+.027,d*.20,w-.04,.022,d*.085,m.accent,.009);
      panel(0,h*.51,-d/2+.041,w,h*.98,.081,m.wood,.035);
      const count=w>=1.28?2:1;
      for(let i=0;i<count;i++){
        const x=count===2?(i-.5)*w*.48:0;
        box(x,base+mattress+.043,-d*.30,w*(count===2?.40:.63),h*.10,d*.18,m.ivory,.033);
      }
      break;
    }
    case "wardrobe": {
      closedCase(h-.012);
      cupboard(h*.52,h*.88,d/2-.024,m.wood);
      panel(0,.056,0,w-.08,.11,d-.06,m.wood);
      break;
    }
    case "bedside": {
      feet(w,d,.085);
      panel(0,(h+.085)/2,0,w,h-.085,d-.028);
      for(const y of [h*.43,h*.74]){
        panel(0,y,d/2-.022,w-.024,h*.26,.023,m.wood);
        handle(0,y,d/2-.011,Math.min(.11,w*.37));
      }
      panel(0,h-.018,0,w,.035,d,m.wood);
      break;
    }
    case "sofa": {
      feet(w,d,.112);
      box(0,h*.27,0,w-.04,h*.32,d,m.fabric,.052);
      box(0,h*.69,-d*.395,w-.03,h*.62,d*.20,m.fabric,.072);
      for(const x of [-w*.448,w*.448]) box(x,h*.46,d*.025,w*.103,h*.48,d*.92,m.fabric,.049);
      const count=w>1.7?3:2;
      for(let i=0;i<count;i++){
        const x=w*.76*((i+.5)/count-.5);
        box(x,h*.52,d*.102,w*.76/count-.013,h*.154,d*.66,m.fabric,.034);
        box(x,h*.73,-d*.25,w*.76/count-.014,h*.40,d*.13,m.fabric,.038);
      }
      box(-w*.29,h*.71,-d*.12,.27,.27,.12,m.accent,.052,-.14);
      box(w*.31,h*.70,-d*.12,.24,.24,.13,m.linen,.049,.12);
      break;
    }
    case "coffee":
    case "dining":
    case "table": {
      const top=h*(item.kind==="coffee"?.12:.065);
      for(const x of [-w*.39,w*.39]) for(const z of [-d*.36,d*.36]){
        panel(x,(h-top)/2,z,.047,h-top,.047,m.wood,.006);
      }
      box(0,h-top/2,0,w,top,d,m.wood,item.kind==="coffee"?.055:.024);
      panel(0,h-top-.038,0,w*.84,.076,d*.76,m.wood);
      break;
    }
    case "chair": {
      const seat=h*.50;
      for(const x of [-w*.38,w*.38]) for(const z of [-d*.37,d*.37]){
        panel(x,seat/2,z,.032,seat,.032,m.wood);
      }
      for(const x of [-w*.38,w*.38]) panel(x,(seat+h)/2,-d*.40,.033,h-seat,.038);
      box(0,seat,0,w-.027,.087,d-.018,m.fabric,.025);
      box(0,h*.82,-d*.38,w-.055,h*.31,d*.15,m.fabric,.032);
      break;
    }
    case "tv": {
      feet(w,d,.08);
      panel(0,.24,0,w,.32,d);
      cupboard(.23,.24,d/2-.028,m.wood,3);
      panel(0,.423,-d*.16,w*.34,.026,d*.37,m.hardware);
      panel(0,.52,-d*.20,.064,.19,.05,m.hardware);
      box(0,(.53+h)/2,-d*.19,w*.88,h-.53,.044,m.black,.014);
      panel(0,(.545+h)/2,-d*.19+.025,w*.835,h-.585,.009,m.screen,.004);
      break;
    }
    case "counter":
    case "sinkCabinet":
    case "stove": {
      const sink=item.kind==="sinkCabinet", stove=item.kind==="stove", top=sink?h-.115:h;
      const baseTop=top-.044;
      panel(0,.053,0,w-.055,.106,d-.08,m.shadow);
      panel(0,(baseTop+.103)/2,-.01,w,baseTop-.103,d-.034,stove?m.hardware:m.wood);
      if(!stove) cupboard(baseTop*.56,baseTop-.15,d/2-.025,m.wood,2);
      if(sink){
        const basinW=w*.70, basinD=d*.63,borderX=(w-basinW)/2,borderZ=(d-basinD)/2;
        for(const side of [-1,1]){
          panel(side*(w-borderX)/2,top-.021,0,borderX,.042,d,m.stone);
          panel(0,top-.021,side*(d-borderZ)/2,basinW,.042,borderZ,m.stone);
        }
        box(0,top-.058,0,basinW,.033,basinD,m.hardware,.034);
        box(0,top-.039,0,basinW*.83,.008,basinD*.80,m.shadow,.030);
        faucet(0,top,-d*.39,.105);
      } else panel(0,top-.023,0,w,.046,d,stove?m.black:m.stone,.012);
      if(stove){
        for(const x of [-w*.243,w*.243]) for(const z of [-d*.245,d*.245]){
          cylinder(x,top-.006,z,.085,.012,m.hardware);
          cylinder(x,top-.002,z,.060,.004,m.black);
        }
        panel(0,top*.90,d/2-.014,w*.86,top*.11,.026,m.black);
        for(const fraction of [-.31,-.14,.14,.31]){
          box(fraction*w,top*.91,d/2-.008,.026,.026,.023,m.hardware,.006);
        }
        panel(0,top*.65,d/2-.012,w*.82,top*.29,.022,m.screen);
        handle(0,top*.79,d/2-.013,w*.70);
        panel(0,top*.43,d/2-.012,w*.82,top*.088,.022,m.black);
      }
      break;
    }
    case "fridge": {
      box(0,h/2,-.015,w,h,d-.03,m.ivory,.038);
      for(const [y,section] of [[h*.31,h*.61],[h*.813,h*.353]]){
        box(0,y,d/2-.025,w-.022,section,.038,m.ivory,.021);
        box(-w*.36,y,d/2-.008,.019,section*.36,.016,m.hardware,.006);
      }
      break;
    }
    case "toilet": {
      box(0,h*.19,d*.06,w*.47,h*.37,d*.44,m.porcelain,.085);
      sphere(0,h*.40,d*.108,w*.5,h*.177,d*.36,m.porcelain);
      sphere(0,h*.472,d*.112,w*.375,h*.09,d*.30,m.ivory);
      sphere(0,h*.54,d*.116,w*.27,h*.013,d*.214,m.basin);
      box(0,h*.72,-d*.336,w*.94,h*.55,d*.303,m.porcelain,.041);
      cylinder(w*.18,h*.986,-d*.34,.022,h*.027,m.hardware);
      break;
    }
    case "basin": {
      box(0,h*.36,0,w*.80,h*.68,d*.78,m.wood,.02);
      panel(0,h*.47,d*.40,w*.74,h*.40,.025,m.wood);
      handle(0,h*.52,d*.43,w*.34);
      const top=h-.109;
      box(0,top-.048,0,w,.097,d,m.porcelain,.034);
      sphere(0,top-.005,d*.06,w*.366,.012,d*.342,m.basin);
      cylinder(0,top+.005,d*.08,.027,.01,m.hardware);
      faucet(0,top,-d*.36,.102);
      break;
    }
    case "shower": {
      box(0,.045,0,w,.09,d,m.porcelain,.029);
      panel(0,.09,0,w-.07,.011,d-.07,m.stone);
      cylinder(-w*.21,.098,-d*.23,.038,.014,m.hardware);
      const screenH=h-.10;
      panel(-w/2+.018,screenH/2+.098,0,.017,screenH,d-.04,m.glass);
      for(const z of [-d*.467,d*.467]) panel(-w/2+.019,screenH/2+.098,z,.025,screenH,.025,m.hardware);
      panel(-w/2+.019,h-.013,0,.028,.025,d-.032,m.hardware);
      cylinder(w*.28,h*.56,-d*.46,.018,h*.63,m.hardware);
      for(const y of [h*.35,h*.74]) panel(w*.28,y,-d*.477,.064,.045,d*.044,m.hardware,.007);
      panel(w*.28,h*.865,-d*.325,.032,.033,d*.30,m.hardware);
      cylinder(w*.28,h*.845,-d*.18,.069,.023,m.hardware);
      break;
    }
  }
  function faucet(x,base,z,height) {
    cylinder(x,base+height*.53,z,.014,height*.91,m.hardware);
    box(x,base+height*.91,z+.047,.029,.027,.116,m.hardware,.010);
    cylinder(x,base+height*.82,z+.096,.013,height*.20,m.hardware);
  }
}
