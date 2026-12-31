import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { buildModel, disposeTree } from "./model.js";
import { frameBounds } from "./camera.js";
import { daylightSky, daylightColor, sunDirection } from "./daylight.js";
import { createSurfaceLibrary } from "./materials.js";
import { buildRoof } from "./roof.js";
import { buildEnvironment } from "./environment.js";
import { roomBounds } from "./interior-layout.js";
import { furnishPlan } from "./furniture-layout.js";
import { createWalkWorld } from "./walk-world.js";
import { WalkControls } from "./walk-controls.js";

const complianceColors = {
  COMPLIANT: 0x248452, NON_COMPLIANT: 0xce372e, NOT_VERIFIABLE: 0xd38b26, NOT_APPLICABLE: 0x7c8594,
};

export class PlanScene {
  constructor(host, onRoom, onContextLoss, visit) {
    this.host = host;
    this.highlights = [];
    this.overlays = [];
    this.overlayMaterials = new Map();
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    const renderer = this.renderer;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.25));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.autoUpdate = false;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.domElement.setAttribute("aria-label", "Maquette 3D interactive du plan");
    host.append(renderer.domElement);
    this.scene = new THREE.Scene();
    this.studio = new THREE.Color(0xe6ebe9);
    this.sky = daylightSky();
    this.surfaces = createSurfaceLibrary();
    this.scene.background = this.studio;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.camera = new THREE.PerspectiveCamera(37, 1, 0.02, 500);
    this.controls = new OrbitControls(this.camera, renderer.domElement);
    this.controls.maxPolarAngle = Math.PI / 2 - 0.035;
    this.controls.addEventListener("change", () => this.invalidate());
    this.controls.addEventListener("start",()=>{this.orbitTransition=null;});
    renderer.domElement.tabIndex=0;
    this.walk=new WalkControls(renderer.domElement,visit.panel,{
      render:()=>this.invalidate(), room:onRoom, active:visit.active, notice:visit.notice,
      exit:()=>this.exitWalk()
    });
    this.reducedMotion=window.matchMedia("(prefers-reduced-motion: reduce)");
    this.onWalkExit=visit.exitFocus;
    this.ambient = new THREE.HemisphereLight(0xf3f7ff, 0xc1b39c, 1.05);
    this.scene.add(this.ambient);
    this.sun = new THREE.DirectionalLight(0xffedd5, 2.5);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(1536, 1536);
    this.sun.shadow.normalBias = .009;
    this.sun.shadow.bias = -.00012;
    this.sun.shadow.radius = 1.7;
    this.scene.add(this.sun, this.sun.target);
    this.abort = new AbortController();
    const options = {signal: this.abort.signal};
    const canvas = renderer.domElement;
    canvas.addEventListener("webglcontextlost", e => { e.preventDefault(); onContextLoss(); }, options);
    let start;
    canvas.addEventListener("pointerdown", e => { start = [e.clientX, e.clientY]; }, options);
    canvas.addEventListener("pointerup", e => {
      if (this.walk.active || this.orbitTransition || !start ||
          Math.hypot(e.clientX-start[0], e.clientY-start[1]) > 4 || e.button !== 0) return;
      const rect = canvas.getBoundingClientRect(), ray = new THREE.Raycaster();
      ray.setFromCamera(new THREE.Vector2(2*(e.clientX-rect.left)/rect.width-1, 1-2*(e.clientY-rect.top)/rect.height), this.camera);
      const groups = Object.values(this.model.layers).filter(g => g.visible);
      const hit = ray.intersectObjects(groups, true)[0]?.object.userData;
      onRoom(hit?.roomId ? hit : null);
    },options);
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(host);
    this.resize();
  }

  resize() {
    const {clientWidth:w, clientHeight:h} = this.host;
    if (!w || !h || (this.width === w && this.height === h)) return;
    this.width = w;
    this.height = h;
    this.renderer.setSize(w,h,false);
    this.camera.aspect = w/h;
    this.camera.updateProjectionMatrix();
    if (this.bounds && !this.walk.active) this.view(this.preset);
    this.invalidate();
  }

  invalidate() {
    if (this.frame || this.disposed) return;
    this.frame = requestAnimationFrame(now => {
      this.frame = 0;
      if (this.host.clientWidth && this.host.clientHeight) {
        let next=false;
        if(this.walk.active){
          const update=this.walk.update(now,this.camera);
          if(update.doorChanged) this.syncDoors();
          next=update.next;
        } else if(this.orbitTransition) next=this.advanceOrbit(now);
        const near=this.walk.active ? .041 : Math.max(.004,this.camera.position.distanceTo(this.controls.target)/250);
        if(near!==this.camera.near){
          this.camera.near=near;
          this.camera.updateProjectionMatrix();
        }
        if(this.preset==="inside" || this.walk.active) this.updateDaylight();
        this.renderer.render(this.scene,this.camera);
        if(this.showStats) this.reportStats();
        if(next) this.invalidate();
      }
    });
  }

  reportStats() {
    let vertices=0, triangles=0;
    for(const group of [this.model.root,this.roof.root,this.environment.root]){
      group.traverseVisible(mesh=>{
        if(!mesh.isMesh) return;
        const g=mesh.geometry, count=mesh.isInstancedMesh?mesh.count:1;
        vertices+=g.attributes.position.count*count;
        triangles+=(g.index?.count??g.attributes.position.count)*count/3;
      });
    }
    const info=this.renderer.info;
    this.onStats?.({vertices,triangles,calls:info.render.calls,geometries:info.memory.geometries,textures:info.memory.textures});
  }

  load(plan, state) {
    this.walk.stop();
    this.orbitTransition=null;
    this.clearComplianceHighlights();
    if(this.environment) disposeTree(this.environment.root);
    if(this.roof) disposeTree(this.roof.root);
    if (this.model) disposeTree(this.model.root);
    if (this.reference) disposeTree(this.reference);
    this.plan = plan;
    this.furniture = furnishPlan(plan);
    this.environment=buildEnvironment(plan,this.surfaces);
    this.walk.setWorld(createWalkWorld(plan,this.environment.layout,this.furniture));
    this.style = state.style;
    this.model = buildModel(plan, false, this.surfaces,state.style,this.environment.layout,this.furniture);
    this.scene.add(this.model.root);
    this.bounds = new THREE.Box3().setFromObject(this.model.root);
    this.roofOptions=this.roofKey(state);
    this.roof=buildRoof(plan,this.surfaces,state,this.environment.layout);
    this.scene.add(this.environment.root,this.roof.root);
    this.parcelBounds=this.bounds.clone();
    for (const layer of this.environment.root.children) {
      if (layer !== this.environment.context) this.parcelBounds.expandByObject(layer);
    }
    if(!this.roof.warning) this.parcelBounds.expandByObject(this.roof.root);
    const center = this.bounds.getCenter(new THREE.Vector3());
    const span = Math.max(1, this.bounds.getSize(new THREE.Vector3()).length());
    this.reference = new THREE.Group();
    const gridSize = Math.max(12, 2 * Math.ceil(span));
    this.grid = new THREE.GridHelper(gridSize, Math.min(100, gridSize), 0xc7cfc4, 0xd7ddd3);
    this.grid.material.toneMapped = false;
    this.grid.position.set(Math.round(center.x),this.bounds.min.y - 0.003,Math.round(center.z));
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(span*12,span*12), new THREE.ShadowMaterial({opacity:0.18}));
    ground.rotation.x = -Math.PI/2;
    ground.position.set(center.x,this.bounds.min.y - 0.009,center.z);
    ground.receiveShadow = true;
    this.axes=new THREE.AxesHelper(Math.min(3,span/4));
    this.reference.add(ground,this.grid,this.axes);
    this.ground=ground;
    this.scene.add(this.reference);

    this.sun.target.position.copy(center);
    this.shadowSpan = Math.max(5, .68*span+2.5);
    const reach = this.shadowSpan;
    Object.assign(this.sun.shadow.camera,{left:-reach,right:reach,top:reach,bottom:-reach,near:.02,far:reach*3.6});
    this.sun.shadow.camera.updateProjectionMatrix();
    this.camera.near = Math.max(0.002,span/4000);
    this.camera.far = Math.max(span*100,this.parcelBounds.getSize(new THREE.Vector3()).length()*12);
    this.controls.minDistance = span*0.065;
    this.controls.maxDistance = this.camera.far*.8;
    this.cut = false;
    this.shadowKey=null;
    this.display(state);
    this.view("iso");
  }

  roofKey(state) { return [state.style,state.profile,state.terrace].join("/"); }

  display(state) {
    if(this.roofOptions!==this.roofKey(state)){
      disposeTree(this.roof.root);
      this.roof=buildRoof(this.plan,this.surfaces,state,this.environment.layout);
      this.scene.add(this.roof.root);
      this.roofOptions=this.roofKey(state);
      this.parcelBounds=this.bounds.clone();
      for(const layer of this.environment.root.children) if(layer!==this.environment.context) this.parcelBounds.expandByObject(layer);
      this.parcelBounds.expandByObject(this.roof.root);
    }
    if (this.cut !== state.cut || this.style !== state.style) {
      this.clearComplianceHighlights();
      disposeTree(this.model.root);
      this.style=state.style;
      this.model = buildModel(this.plan, state.cut, this.surfaces,state.style,this.environment.layout,this.furniture);
      this.scene.add(this.model.root);
      this.syncDoors();
      this.cut = state.cut;
      this.setComplianceHighlights(this.highlights);
    }
    for (const [key,layer] of Object.entries(this.model.layers)) layer.visible = state[key];
    const details=this.model.details;
    details.root.visible=state.details;
    details.parts.exterior.visible=state.exterior;
    details.parts.interior.visible=state.interior;
    details.parts.furniture.visible=state.furniture && state.floors;
    this.walk.world.configure(state.environment,details.parts.furniture.visible,
      state.cut?Math.min(.85,this.plan.height):this.plan.height);
    if(this.walk.active && !this.walk.world.valid(this.walk.pose)){
      if(!this.startWalk(this.walk.currentRoom?.id) && !this.startWalk()) this.exitWalk();
    }
    this.realistic=state.realistic;
    this.environment.context.visible=state.realistic;
    this.environment.boundary.visible=state.boundary;
    this.environment.root.visible=state.environment;
    this.scene.background=state.realistic ? this.sky : this.studio;
    this.scene.environment=state.realistic ? this.sky : null;

    this.scene.environmentIntensity = .43;
    this.scene.backgroundIntensity = .88;
    const span = Math.max(this.environment.layout.plot.w,this.environment.layout.plot.h,15);
    this.scene.fog = state.realistic ? new THREE.Fog(daylightColor,span*2.6,span*8.5) : null;
    const shadowSize = state.highQuality ? 2048 : 1536;
    if (this.sun.shadow.mapSize.x !== shadowSize) {
      this.sun.shadow.map?.dispose();
      this.sun.shadow.map = null;
      this.sun.shadow.mapSize.set(shadowSize,shadowSize);
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1,state.highQuality?1.75:1.25));
    }
    const direction = state.realistic ? sunDirection : new THREE.Vector3(-.92,1.25,.55).normalize();
    this.sun.position.copy(this.sun.target.position).addScaledVector(direction, this.shadowSpan*1.8);
    this.updateDaylight();
    this.roof.root.visible=state.roof && !state.cut && !this.roof.warning;
    const interior=this.model.interior;
    interior.root.visible=state.details;
    interior.ceiling.visible=state.roof && state.interior && !state.cut;
    // The one-sided interior finish must never substitute for an exterior shadow caster.
    if(this.model.furnitureContact) this.model.furnitureContact.visible=state.realistic && !state.wire;
    for(const [key,layer] of Object.entries(interior.layers)){
      layer.group.visible=state[key];
      layer.contact.visible=state.floors && state.realistic && !state.wire;
    }
    this.axes.visible=state.axes;
    this.grid.visible=state.grid;
    this.grid.position.y=state.environment?Math.min(-.002,this.environment.layout.elevation+.036):this.bounds.min.y-.003;
    this.ground.visible=!state.environment;
    this.showStats=state.stats;
    const shadowKey=[this.roofOptions,state.cut,state.style,state.details,state.exterior,state.interior,
      state.floors,state.furniture,state.environment,state.boundary,this.roof.root.visible,state.realistic,state.highQuality,state.wire].join("/");
    if(this.shadowKey!==shadowKey) this.renderer.shadowMap.needsUpdate=true;
    this.shadowKey=shadowKey;
    for(const group of [this.model.root,this.roof.root,this.environment.root]){
      group.traverse(mesh=>{
        if(mesh.isMesh) for(const material of [mesh.material].flat()) material.wireframe=state.wire;
      });
    }
    this.invalidate();
  }

  clearComplianceHighlights() {
    for (const overlay of this.overlays) overlay.removeFromParent();
    for (const material of this.overlayMaterials.values()) material.dispose();
    this.overlays = [];
    this.overlayMaterials.clear();
  }

  setComplianceHighlights(highlights) {
    this.highlights = highlights;
    this.clearComplianceHighlights();
    if (!this.model || !highlights.length) {
      this.invalidate();
      return;
    }
    const lookup = new Map(highlights.map(item => [`${item.kind}:${item.id}`, item.status]));
    const matches = [];
    this.model.root.traverse(mesh => {
      if (!mesh.isMesh) return;
      const {roomId, wallId, openingId} = mesh.userData;
      const key = openingId ? `opening:${openingId}` : roomId ? `room:${roomId}` : `wall:${wallId}`;
      const status = lookup.get(key);
      if (status && Object.hasOwn(complianceColors, status)) matches.push([mesh, status]);
    });
    for (const [mesh, status] of matches) {
      if (!this.overlayMaterials.has(status)) this.overlayMaterials.set(status, new THREE.MeshBasicMaterial({
        color:complianceColors[status], transparent:true, opacity:.64, depthWrite:false,
        polygonOffset:true, polygonOffsetFactor:-2, polygonOffsetUnits:-2, toneMapped:false,
      }));
      const overlay = new THREE.Mesh(mesh.geometry, this.overlayMaterials.get(status));
      overlay.raycast = () => {};
      mesh.add(overlay);
      this.overlays.push(overlay);
    }
    this.invalidate();
  }


  updateDaylight() {
    const inside = this.realistic &&
      (this.preset==="inside" || (this.walk.active && this.walk.world.roomAt(this.walk.pose)));
    const position=this.camera.position;
    const room=inside && this.plan?.floors.find(room=>{
      const [x,y,endX,endY]=roomBounds(room);
      return position.x>=x && position.x<=endX && -position.z>=y && -position.z<=endY;
    });
    const daylight=this.model?.daylight.get(room?.id) ?? .48;
    const key=[this.realistic,Boolean(inside),daylight].join("/");
    if(this.lightingKey===key) return;
    this.lightingKey=key;
    this.renderer.toneMappingExposure = inside ? 1.18-.17*daylight : this.realistic ? .97 : 1;
    this.ambient.color.set(inside ? 0xe9eeff : this.realistic ? 0xe3edff : 0xf3f7ff);
    this.ambient.groundColor.set(inside ? 0xcfc7b8 : this.realistic ? 0xc6b7a2 : 0xc1b39c);
    this.ambient.intensity = inside ? 1.24-.34*daylight : this.realistic ? .72 : 1.05;
    this.sun.color.set(this.realistic ? 0xfff1dd : 0xffedd5);
    this.sun.intensity = inside ? 2.85 : this.realistic ? 3.05 : 2.5;
    this.sun.shadow.intensity = this.realistic ? .92 : 1;
  }

  syncDoors() {
    for(const [id,pivot] of this.model.details.doors){
      pivot.rotation.y=this.walk.world.doors.get(id)?.angle ?? 0;
    }
    this.renderer.shadowMap.needsUpdate=true;
  }

  startWalk(roomId,reset=false){
    const active=this.walk.active;
    if(!this.walk.enter(roomId,reset)) return false;
    if(!active) this.previousView=this.preset;
    this.orbitTransition=null;
    this.controls.enabled=false;
    this.preset="immersive";
    this.camera.fov=53;
    this.camera.updateProjectionMatrix();
    this.walk.update(performance.now(),this.camera);
    this.jumpCamera();
    this.invalidate();
    return true;
  }

  exitWalk(){
    if(this.walk.active){
      this.view(this.previousView ?? "iso",true);
      this.onWalkExit();
    }
  }

  jumpCamera(){
    if(this.reducedMotion.matches) return;
    this.host.classList.remove("viewer-camera-arrive");
    // Restart the short fade when switching rooms or crossing an interior wall.
    void this.host.offsetWidth;
    this.host.classList.add("viewer-camera-arrive");
  }

  advanceOrbit(now){
    const t=this.orbitTransition;
    const s=Math.min(1,(now-t.started)/320);
    const fade=s*s*(3-2*s);
    this.controls.target.copy(t.fromTarget).lerp(t.target,fade);
    const arc=new THREE.Spherical(
      THREE.MathUtils.lerp(t.from.radius,t.to.radius,fade),
      THREE.MathUtils.lerp(t.from.phi,t.to.phi,fade),t.from.theta+t.turn*fade
    );
    this.camera.position.setFromSpherical(arc).add(this.controls.target);
    this.controls.update();
    if(s===1) this.orbitTransition=null;
    return s<1;
  }

  view(preset = "iso", animate=false) {
    const jump=this.walk.active || this.preset==="inside" || preset==="inside";
    const animateOrbit=animate && !jump && !this.reducedMotion.matches;
    this.orbitTransition=null;
    this.walk.stop();
    this.controls.enabled=true;
    this.camera.fov=37;
    this.preset = preset;
    this.updateDaylight();
    const box=preset==="parcel"?this.parcelBounds:this.bounds.clone();
    if(preset!=="parcel" && this.roof.root.visible) box.expandByObject(this.roof.root);
    const directions={west:[-1,.86,.7],east:[1,.86,-.7],north:[-.7,.86,-1],south:[.7,.86,1]};
    if (preset==="inside") {
      const room=this.plan.floors.reduce((a,b)=>a.area>b.area?a:b);
      const [x,,z]=room.position, [w,,d]=room.size;
      const h=Math.min(1.55,this.plan.height*.6);
      this.controls.minDistance=.01;
      this.camera.position.set(x-w*.32,h,z+d*.32);
      this.controls.target.set(x+w*.22,h-.10,z-d*.22);
      this.camera.updateProjectionMatrix();
      this.controls.update();
      if(animate) this.jumpCamera();
      this.invalidate();
      return;
    }
    this.controls.minDistance=Math.max(.05,this.bounds.getSize(new THREE.Vector3()).length()*.05);
    const eye=preset==="parcel" || this.realistic ? [...directions[this.environment.layout.edge]] : undefined;
    if(eye && this.realistic) eye[1]=preset==="parcel" ? .72 : .33;
    const fit = frameBounds(box,this.camera.aspect,this.camera.fov,preset === "top",eye);
    if(animateOrbit){
      const from=new THREE.Spherical().setFromVector3(this.camera.position.clone().sub(this.controls.target));
      const to=new THREE.Spherical().setFromVector3(fit.position.clone().sub(fit.center));
      const turn=THREE.MathUtils.euclideanModulo(to.theta-from.theta+Math.PI,2*Math.PI)-Math.PI;
      this.orbitTransition={from,to,turn,fromTarget:this.controls.target.clone(),target:fit.center,started:performance.now()};
    } else {
      this.camera.position.copy(fit.position);
      this.controls.target.copy(fit.center);
      if(animate) this.jumpCamera();
    }
    this.camera.updateProjectionMatrix();
    this.controls.update();
    this.invalidate();
  }

  dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.frame);
    this.observer.disconnect();
    this.abort.abort();
    this.clearComplianceHighlights();
    this.walk.dispose();
    this.controls.dispose();
    if(this.environment) disposeTree(this.environment.root);
    if(this.roof) disposeTree(this.roof.root);
    if (this.model) disposeTree(this.model.root);
    if (this.reference) disposeTree(this.reference);
    this.scene.environment = null;
    this.scene.background = null;
    this.sky.dispose();
    this.surfaces.dispose();
    this.sun.shadow.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.renderer.domElement.remove();
  }
}
