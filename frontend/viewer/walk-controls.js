import { WALK_SPEED } from "./walk-world.js";

const moves={
  w:[0,1],z:[0,1],arrowup:[0,1],
  s:[0,-1],arrowdown:[0,-1],
  a:[-1,0],q:[-1,0],arrowleft:[-1,0],
  d:[1,0],arrowright:[1,0]
};
const limit=(n,low,high)=>Math.max(low,Math.min(high,n));

export class WalkControls {
  constructor(canvas,panel,callbacks) {
    this.canvas=canvas;
    this.panel=panel;
    this.callbacks=callbacks;
    this.keys=new Set();
    this.touches=new Map();
    this.abort=new AbortController();
    this.active=false;
    this.doorButton=panel.querySelector("[data-walk-door]");
    const options={signal:this.abort.signal};
    const focusScope=panel.parentElement;
    focusScope.addEventListener("keydown",event=>this.key(event),options);
    window.addEventListener("keyup",event=>this.keys.delete(event.key.toLowerCase()),options);
    window.addEventListener("blur",()=>this.clearInput(),options);
    document.addEventListener("visibilitychange",()=>{if(document.hidden)this.clearInput();},options);
    focusScope.addEventListener("focusout",event=>{
      if(!focusScope.contains(event.relatedTarget)) this.clearInput();
    },options);
    canvas.addEventListener("pointerdown",event=>{
      if(!this.active || this.drag || event.button!==0) return;
      this.drag={id:event.pointerId,x:event.clientX,y:event.clientY,touch:event.pointerType==="touch"};
      canvas.setPointerCapture(event.pointerId);
      canvas.focus({preventScroll:true});
    },options);
    canvas.addEventListener("pointermove",event=>{
      if(!this.active || this.drag?.id!==event.pointerId) return;
      const gain=this.drag.touch ? .006 : .0042;
      this.pose.yaw+=(event.clientX-this.drag.x)*gain;
      this.pose.pitch=limit(this.pose.pitch-(event.clientY-this.drag.y)*gain,-1.14,1.14);
      this.drag.x=event.clientX; this.drag.y=event.clientY;
      this.callbacks.render();
    },options);
    const release=event=>{
      this.touches.delete(event.pointerId);
      if(this.drag?.id===event.pointerId) this.drag=null;
    };
    for(const event of ["pointerup","pointercancel","lostpointercapture"]){
      canvas.addEventListener(event,release,options);
      panel.addEventListener(event,release,options);
    }
    const exitButton=panel.querySelector("[data-exit-walk]");
    let exitTouch;
    exitButton.addEventListener("pointerdown",event=>{
      if(event.pointerType==="touch") exitTouch={id:event.pointerId,x:event.clientX,y:event.clientY};
    },options);
    exitButton.addEventListener("pointercancel",()=>{exitTouch=null;},options);
    exitButton.addEventListener("pointerup",event=>{
      if(exitTouch?.id!==event.pointerId) return;
      const moved=Math.hypot(event.clientX-exitTouch.x,event.clientY-exitTouch.y);
      exitTouch=null;
      if(this.active && moved<15) this.callbacks.exit();
    },options);
    panel.addEventListener("pointerdown",event=>{
      const direction=event.target.closest("[data-walk-move]")?.dataset.walkMove;
      if(!this.active || !direction) return;
      event.preventDefault();
      event.target.setPointerCapture(event.pointerId);
      this.touches.set(event.pointerId,direction);
      this.wake();
    },options);
    panel.addEventListener("click",event=>{
      if(event.target.closest("[data-walk-door]")){
        this.canvas.focus({preventScroll:true});
        this.useDoor();
      }
      const direction=event.target.closest("[data-walk-move]")?.dataset.walkMove;
      if(this.active && direction && event.detail===0){
        this.step(moves[direction],.18);
        this.callbacks.render();
      }
    },options);
  }

  key(event) {
    if(!this.active || event.ctrlKey || event.altKey || event.metaKey) return;
    const key=event.key.toLowerCase();
    if(key==="escape"){event.preventDefault();this.callbacks.exit();return;}
    if(key==="e" && !event.repeat){event.preventDefault();this.useDoor();return;}
    if(!Object.hasOwn(moves,key)) return;
    event.preventDefault();
    this.keys.add(key);
    this.wake();
  }

  clearInput() {
    this.keys.clear();
    this.touches.clear();
    if(this.drag && this.canvas.hasPointerCapture(this.drag.id)) this.canvas.releasePointerCapture(this.drag.id);
    this.drag=null;
    this.last=0;
  }

  setWorld(world) {
    this.stop();
    this.world=world;
  }

  enter(roomId,reset=false) {
    const world=this.world;
    const pose=roomId?world?.roomPose(roomId):reset && this.start && world?.valid(this.start)?
      this.start:world?.entryPose() ?? world?.roomPose();
    if(!pose){
      this.callbacks.notice("Aucun emplacement libre pour la visite.");
      return false;
    }
    this.clearInput();
    if(!this.active) this.start=pose;
    this.pose={...pose,pitch:-.12,eye:world.eye+world.level(pose)};
    this.currentRoom=undefined;
    this.active=true;
    this.panel.hidden=false;
    this.canvas.setAttribute("aria-describedby","walk-guide");
    this.canvas.focus({preventScroll:true});
    this.callbacks.active(true);
    this.callbacks.notice("");
    this.callbacks.render();
    return true;
  }

  stop() {
    this.clearInput();
    this.start=null;
    if(!this.active) return;
    this.active=false;
    for(const door of this.world.doors.values()) door.target=door.angle;
    this.panel.hidden=true;
    this.canvas.removeAttribute("aria-describedby");
    this.callbacks.active(false);
    this.callbacks.room(null);
  }

  wake() {
    if(!this.last) this.last=performance.now();
    this.callbacks.render();
  }

  step([side,forward],distance) {
    const {yaw}=this.pose;
    const dx=distance*(side*Math.cos(yaw)+forward*Math.sin(yaw));
    const dy=distance*(forward*Math.cos(yaw)-side*Math.sin(yaw));
    const next=this.world.move(this.pose,dx,dy);
    this.pose.x=next.x;this.pose.y=next.y;
  }

  useDoor() {
    if(!this.active) return;
    const door=this.world.nearby(this.pose,this.pose.yaw);
    if(this.world.toggle(door,this.pose)){
      this.callbacks.notice("");
      this.wake();
    } else if(door) {
      this.callbacks.notice(door.operation==="sliding"?"Porte coulissante fixe dans la visite.":"Dégagement insuffisant autour de la porte.");
    }
  }

  update(now,camera) {
    const dt=this.last?limit((now-this.last)/1000,0,.05):0;
    const directions=new Set([...this.keys,...this.touches.values()]);
    let side=0, forward=0;
    for(const key of directions){
      side+=moves[key][0];forward+=moves[key][1];
    }
    const magnitude=Math.hypot(side,forward);
    if(magnitude) this.step([side/magnitude,forward/magnitude],WALK_SPEED*dt);
    const doorChanged=this.world.advanceDoors(dt,this.pose);
    const eye=this.world.eye+this.world.level(this.pose);
    this.pose.eye+=Math.min(1,dt*11)*(eye-this.pose.eye);
    if(Math.abs(eye-this.pose.eye)<.002) this.pose.eye=eye;
    camera.position.set(this.pose.x,this.pose.eye,-this.pose.y);
    const angle=Math.cos(this.pose.pitch);
    camera.lookAt(this.pose.x+Math.sin(this.pose.yaw)*angle,
      this.pose.eye+Math.sin(this.pose.pitch),-this.pose.y-Math.cos(this.pose.yaw)*angle);
    const room=this.world.roomAt(this.pose) ?? null;
    if(room!==this.currentRoom){this.currentRoom=room;this.callbacks.room(room);}
    const door=this.world.nearby(this.pose,this.pose.yaw);
    if(!door && document.activeElement===this.doorButton) this.canvas.focus({preventScroll:true});
    this.doorButton.hidden=!door;
    this.doorButton.disabled=door?.operation==="sliding";
    this.doorButton.textContent=door?.operation==="sliding"?"Porte coulissante":
      door?.target?"Fermer la porte · E":"Ouvrir la porte · E";
    const animating=doorChanged;
    const next=Boolean(magnitude || animating || this.pose.eye!==eye);
    this.last=next ? now : 0;
    return {doorChanged,next};
  }

  dispose() {this.stop();this.abort.abort();}
}
