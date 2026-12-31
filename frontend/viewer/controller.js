import { preparePlan } from "./geometry.js";

export function connectViewer(root) {
  const host = root.querySelector(".scene-host");
  const message = root.querySelector("[role=status]");
  const retry = root.querySelector("[data-retry]");
  const roomInfo = root.querySelector("[data-room]");
  const controls = root.querySelector("fieldset");
  const roomSelect=root.querySelector("[data-walk-room]");
  const walkButton=root.querySelector("[data-immersive]");
  const orbitGuide=root.querySelector("[data-orbit-guide]");
  const walkGuide=root.querySelector("#walk-guide");
  const reset=root.querySelector('[data-view="reset"]');
  const signal = new AbortController();
  let scene, latest, revision = 0, highlights = [];
  const stats=root.querySelector("[data-stats]");
  const note=root.querySelector("[data-provenance]");
  const state = { exterior:true, interior:true, floors:true, grid:true, cut:false,
    style:"", profile:"auto", terrace:true, environment:false, realistic:false, boundary:false, roof:false, details:true, furniture:true, wire:false, axes:false, highQuality:false, stats:false };
  function updateNotes() {
    root.querySelector('[data-layer="boundary"]').disabled=!state.environment;
    root.querySelector('[data-layer="terrace"]').disabled=!state.roof || state.cut || scene.roof.kind!=="flat";
    const notes=[];
    if(state.environment) notes.push(scene.environment.layout.illustrativeExtent
      ? "Abords et limites illustratifs, sans valeur cadastrale."
      : "Paysage illustratif sur l’emprise du terrain fourni.");
    if(state.style || state.roof) notes.push("Détails illustratifs, sans validation structurelle.");
    if(state.furniture && state.floors && scene.furniture.length) notes.push("Mobilier illustratif, selon les dégagements disponibles.");
    if(state.details) notes.push("Menuiseries et finitions du plan ou de présentation. Plafonds et plinthes illustratifs.");
    if(state.roof && !state.cut && !scene.roof.warning) {
      const source=scene.plan.design.roof?.provenance??"assumed";
      const origins={measured:"mesurée",extracted:"extraite",manual:"spécifiée",inferred:"inférée",
        assumed:"supposée",illustrative:"illustrative"};
      notes.push(state.profile!=="auto" || state.style || scene.roof.note ? "Profil et parements illustratifs." : "Toiture "+origins[source]+".");
      if(scene.roof.note) notes.push(scene.roof.note);
    }
    if(state.environment && !scene.environment.layout.streetClear) notes.push("Voirie omise · dégagement insuffisant.");
    if(state.roof && scene.roof.warning) notes.push(scene.roof.warning);
    note.textContent=notes.join(" ");
    stats.hidden=!state.stats;
  }
  function fail(text) {
    note.textContent=""; stats.hidden=true;
    scene?.dispose();
    scene = null;
    root.dataset.state = "error";
    message.textContent = text;
    controls.disabled = true;
    retry.hidden = false;
  }
  async function load(plan) {
    const id = ++revision;
    latest = plan;
    roomInfo.textContent = "";
    root.dataset.state = "loading";
    message.textContent = "Construction de la maquette…";
    controls.disabled = true;
    retry.hidden = true;
    try {
      const geometry = preparePlan(plan);
      const {PlanScene} = await import("./scene.js");
      if (id !== revision) return;
      scene ??= new PlanScene(host, room => {
        roomInfo.textContent = room ? room.name + " · " + room.area.toLocaleString("fr-FR",{maximumFractionDigits:2}) + " m²" : "";
      }, () => fail("Le contexte graphique a été interrompu. Vous pouvez relancer la vue 3D."),{
        panel:root.querySelector("[data-walk-panel]"),
        active(active){
          walkButton.setAttribute("aria-pressed",String(active));
          orbitGuide.hidden=active;
          walkGuide.hidden=!active;
          reset.textContent=active?"Repartir du départ":"Recentrer";
          if(!active){
            roomSelect.value="";
            message.textContent="";
          }
        },
        notice(text){message.textContent=text;},
        exitFocus(){walkButton.focus({preventScroll:true});}
      });
      scene.onStats=metrics=>{
        stats.textContent=metrics.vertices+" sommets · "+metrics.triangles+" triangles · "+metrics.calls+
          " appels de dessin · "+metrics.geometries+" géométries GPU · "+metrics.textures+" textures";
      };
      scene.load(geometry,state);
      roomSelect.replaceChildren(new Option("Choisir une pièce…",""));
      for(const room of scene.walk.world.rooms){
        roomSelect.add(new Option(room.name+" · "+room.area.toLocaleString("fr-FR",{maximumFractionDigits:2})+" m²",room.id));
      }
      scene.setComplianceHighlights(highlights);
      updateNotes();
      root.dataset.state = "ready";
      message.textContent = geometry.walls.length ? "" : "Ce plan décrit uniquement les sols. Aucun mur fourni.";
      controls.disabled = false;
    } catch (e) {
      if (id !== revision) return;
      const text = /webgl/i.test(e.message) ? "WebGL 2 est indisponible. Vérifiez l’accélération graphique du navigateur." :
        /module|fetch|import/i.test(e.message) ? "Ressources 3D indisponibles. Préparez les fichiers locaux avec le lanceur." : e.message;
      fail(text + " L’aperçu 2D reste disponible.");
    }
  }
  document.addEventListener("plan-changed", e => load(e.detail), {signal:signal.signal});
  document.addEventListener("compliance-highlight", e => {
    highlights = e.detail;
    scene?.setComplianceHighlights(highlights);
  }, {signal:signal.signal});
  root.addEventListener("click",e => {
    if (e.target.closest("[data-retry]")) load(latest);
    if(scene && e.target.closest("[data-immersive]")){
      if(scene.walk.active) scene.exitWalk(); else scene.startWalk();
      return;
    }
    if(scene && e.target.closest("[data-exit-walk]")){
      scene.exitWalk();
      return;
    }
    const mode=e.target.closest("[data-mode]")?.dataset.mode;
    if(scene && mode) {
      state.realistic=mode==="realistic";
      const layers={environment:state.realistic,roof:state.realistic,grid:!state.realistic,cut:false};
      for (const [key,value] of Object.entries(layers)) {
        state[key]=value;
        root.querySelector('[data-layer="'+key+'"]').checked=value;
      }
      for (const button of root.querySelectorAll("[data-mode]")) button.setAttribute("aria-pressed",String(button.dataset.mode===mode));
      scene.display(state);
      scene.view("iso",true);
      updateNotes();
    }
    const preset = e.target.closest("[data-view]")?.dataset.view;
    if (scene && preset) {
      if(preset==="parcel" && !state.environment) {
        root.querySelector('[data-layer="environment"]').checked=true;
        state.environment=true;
        scene.display(state);
        updateNotes();
      }
      if(preset==="reset" && scene.walk.active) scene.startWalk(undefined,true);
      else scene.view(preset==="reset" ? "iso" : preset,true);
    }
  },{signal:signal.signal});
  root.addEventListener("change", e => {
    if(scene && e.target===roomSelect && roomSelect.value){
      scene.startWalk(roomSelect.value);
      roomSelect.value="";
      return;
    }
    const appearance=e.target.dataset.appearance;
    if(appearance==="style" || appearance==="profile"){
      state[appearance]=e.target.value;
      scene?.display(state);
      if(scene) updateNotes();
      return;
    }
    const key = e.target.dataset.layer;
    if (!Object.hasOwn(state,key)) return;
    state[key] = e.target.checked;
    if(!scene?.walk.active) roomInfo.textContent = "";
    scene?.display(state);
    if(scene) updateNotes();
  },{signal:signal.signal});
  return () => { revision++; signal.abort(); scene?.dispose(); };
}
