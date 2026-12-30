// Interface ArchiGen AI : parcours plan -> thermique. Aucune donnée n'est injectée via innerHTML.
import { connectViewer } from "./viewer/controller.js";
import { connectPlanImport } from "./plan-import.js";
import { connectCompliance } from "./compliance.js";
import { drawArchitectPlan, serializePlan } from "./plan-render.js";
import { connectEditor } from "./editor.js";
const $ = (id) => document.getElementById(id);
const releaseViewer = connectViewer($("view3d"));
window.addEventListener("pagehide", e => { if (!e.persisted) releaseViewer(); });
const SVGNS = "http://www.w3.org/2000/svg";
let currentPlan = null;

function el(tag, attrs = {}, text) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text !== undefined) e.textContent = text;
  return e;
}

// ---------- appels API & erreurs ----------
const clock = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;

async function api(path, options = {}) {
  let resp;
  const started = Date.now();
  try {
    resp = await fetch(path, options);
  } catch {
    const elapsed = Date.now() - started;
    // Une coupure après plusieurs minutes vient souvent d'une requête trop longue, pas d'un serveur éteint.
    throw new Error(elapsed > 60000
      ? `Connexion interrompue après ${clock(elapsed)} : la requête a peut-être dépassé le délai accepté par le navigateur. Vérifiez que l'API tourne, puis réessayez.`
      : "Serveur injoignable. Vérifiez que l'API est lancée.");
  }
  let body = null;
  try { body = await resp.json(); } catch { /* corps non JSON */ }
  if (!resp.ok) {
    const err = body?.error;
    let msg = err?.message || body?.detail || `Erreur ${resp.status}`;
    if (err?.details?.length) msg += " — " + err.details.map((d) => `${d.field || d.loc || ""} ${d.message || d.msg || ""}`).join("; ");
    if (err?.fallback) msg += " (" + err.fallback + ")";
    throw Object.assign(new Error(msg), {payload:err});
  }
  return body;
}

function showError(msg) { const b = $("error"); b.textContent = msg; b.hidden = !msg; }

async function guarded(button, fn) {
  showError("");
  if (button) button.disabled = true;
  try { await fn(); } catch (e) { showError(e.message); } finally { if (button) button.disabled = false; }
}

const postJSON = (path, data) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
const compliance = connectCompliance({api, showError});

// ---------- onglets & statut ----------
$("tabs").addEventListener("click", (e) => {
  const tab = e.target.dataset?.tab;
  if (!tab) return;
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b === e.target));
  document.querySelectorAll(".tab").forEach((s) => (s.hidden = s.id !== "tab-" + tab));
  showError("");
  if (tab === "quality") loadMetrics();
});

// Point de départ : un seul panneau source affiché à la fois (décrire, importer une image, charger un JSON).
function selectSource(name) {
  for (const tab of $("source-tabs").children) {
    const active = tab.dataset.source === name;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    $("source-" + tab.dataset.source).hidden = !active;
  }
}
$("source-tabs").addEventListener("click", (e) => {
  const tab = e.target.closest("[data-source]");
  if (tab) selectSource(tab.dataset.source);
});
$("source-tabs").addEventListener("keydown", (e) => {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
  if (!step) return;
  const tabs = [...$("source-tabs").children], next = tabs[(tabs.indexOf(document.activeElement) + step + tabs.length) % tabs.length];
  selectSource(next.dataset.source);
  next.focus();
});
// Un exemple de description remplit le champ ; l'utilisateur lance lui-même la génération.
$("nl-examples").addEventListener("click", (e) => {
  if (e.target.tagName !== "BUTTON") return;
  $("nl-text").value = e.target.textContent;
  $("nl-text").focus();
});
// Choisir une image ouvre le parcours d'import, d'où qu'elle vienne.
$("img-file").addEventListener("change", (e) => { if (e.target.files.length) selectSource("image"); });

async function loadStatus() {
  const box = $("status");
  box.replaceChildren();
  try {
    const h = await api("/api/health");
    const add = (label, ok) => box.append(el("span", { class: "pill " + (ok ? "ok" : "ko") }, `${label} : ${ok ? "OK" : "indisponible"}`));
    add("Thermique", h.thermal_model_trained);
    add("Génération", h.modules.planner.available);
    add("Import", h.modules.plan_import.available);
  } catch (e) { box.append(el("span", { class: "pill ko" }, "API hors ligne")); }
}

// ---------- plan : chargement et rendu 2D ----------
function showWarnings(list = []) {
  const ul = $("plan-warnings");
  ul.replaceChildren(...list.map((w) => el("li", {}, w)));
  ul.hidden = list.length === 0;
}

let outlinedSite = null;   // terrain dessiné du plan affiché (terrain.js), retracé après chaque nouveau rendu 2D
function setPlan(plan, presentation) {
  outlinedSite = null;
  $("viewer-example").value = "";
  showWarnings();
  currentPlan = plan;
  $("plan-json").value = JSON.stringify(plan, null, 2);
  renderPlan(plan);
  const area = plan.rooms.reduce((s, r) => s + r.w * r.h, 0);
  const count = plan.import_metadata?.spaces?.length;
  const summary = count ? `${count} espaces` : `${plan.rooms.length} pièces`;
  $("plan-info").textContent = `${summary}, ${plan.walls.length} murs, ${plan.openings.length} ouvertures — ${area.toFixed(1)} m² au total`;
  document.dispatchEvent(new CustomEvent("plan-changed", { detail: plan })); // point d'accroche pour la 3D (Personne 2)
  compliance.setPlan(plan, presentation);
}

// Nom de la pièce, réduit ou coupé en deux lignes pour tenir dans sa largeur (~0,55 em par lettre).
function roomLabel(svg, r) {
  const name = r.name || r.id;
  const fit = (s) => (0.9 * r.w) / (s.length * 0.55);
  let lines = [name];
  let size = Math.min(0.45, fit(name));
  if (size < 0.3 && name.includes(" ")) {
    const words = name.split(" "), cut = Math.ceil(words.length / 2);
    lines = [words.slice(0, cut).join(" "), words.slice(cut).join(" ")];
    size = Math.min(0.45, fit(lines.reduce((a, b) => (a.length >= b.length ? a : b))));
  }
  size = Math.max(size, 0.2);
  const x = r.x + r.w / 2, y = -(r.y + r.h / 2) - ((lines.length - 1) * size * 1.1) / 2;
  const text = document.createElementNS(SVGNS, "text");
  text.setAttribute("aria-label", name);
  text.setAttribute("font-size", size);
  text.setAttribute("text-anchor", "middle");
  lines.forEach((line, i) => {
    const span = document.createElementNS(SVGNS, "tspan");
    span.setAttribute("x", x);
    span.setAttribute("y", y + i * size * 1.1);
    span.textContent = line;
    text.append(span);
  });
  svg.append(text);
}

// Aperçu 2D : plan d'architecte (plan-render.js) ou schéma en rectangles.
function renderPlan(plan) {
  if ($("plan-style").value === "architecte")
    $("plan-view").replaceChildren(drawArchitectPlan(plan, { furniture: $("plan-furniture").checked }));
  else renderSchema(plan);
}
for (const id of ["plan-style", "plan-furniture"]) $(id).addEventListener("change", () => {
  $("plan-furniture").disabled = $("plan-style").value !== "architecte";
  if (!currentPlan) return;
  renderPlan(currentPlan);
  if (outlinedSite) window.archigenOutline?.(outlinedSite);
  document.dispatchEvent(new CustomEvent("plan-redrawn", { detail: currentPlan }));   // la conformité repose ses surlignages
});

// Téléchargement du plan affiché : SVG autonome, ou PNG rendu depuis ce SVG.
function savePlan(blob, extension) {
  const link = el("a", { href: URL.createObjectURL(blob), download: `${currentPlan?.plan_id || "plan"}.${extension}` });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
function exportPlan(kind) {
  const svg = $("plan-view").querySelector("svg");
  if (!svg) return showError("Chargez ou générez d'abord un plan.");
  const { text, width, height } = serializePlan(svg, kind === "png" ? 2400 : 1600);
  const blob = new Blob([text], { type: "image/svg+xml;charset=utf-8" });
  if (kind === "svg") return savePlan(blob, "svg");
  const image = new Image(), url = URL.createObjectURL(blob);
  image.onload = () => {
    const canvas = el("canvas", { width, height }), context = canvas.getContext("2d");
    context.fillStyle = "#fff";
    context.fillRect(0, 0, width, height);
    context.drawImage(image, 0, 0, width, height);
    URL.revokeObjectURL(url);
    canvas.toBlob((png) => savePlan(png, "png"), "image/png");
  };
  image.onerror = () => { URL.revokeObjectURL(url); showError("Export PNG impossible dans ce navigateur : utilisez l'export SVG."); };
  image.src = url;
}
$("plan-export-svg").onclick = () => exportPlan("svg");
$("plan-export-png").onclick = () => exportPlan("png");
// Export BIM : le serveur construit le fichier IFC4 à partir du plan courant.
$("plan-export-ifc").onclick = (e) => guarded(e.target, async () => {
  if (!currentPlan) throw new Error("Chargez ou générez d'abord un plan.");
  const plan = currentPlan;
  const resp = await fetch("/api/plan/export/ifc", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(plan) })
    .catch(() => { throw new Error("Serveur injoignable. Vérifiez que l'API est lancée."); });
  if (!resp.ok) {
    const body = await resp.json().catch(() => null);
    throw new Error(body?.error?.message || `Export IFC impossible (erreur ${resp.status}).`);
  }
  const link = el("a", { href: URL.createObjectURL(await resp.blob()), download: `${plan.plan_id || "plan"}.ifc` });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});

function renderSchema(plan) {
  const xs = plan.rooms.flatMap((r) => [r.x, r.x + r.w]);
  const ys = plan.rooms.flatMap((r) => [r.y, r.y + r.h]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const m = 1;
  const svg = document.createElementNS(SVGNS, "svg");
  svg.setAttribute("viewBox", `${x0 - m} ${-(y1 + m)} ${x1 - x0 + 2 * m} ${y1 - y0 + 2 * m}`); // y inversé : nord en haut
  const add = (tag, attrs, text) => {
    const n = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    svg.append(n);
  };
  const spaces = plan.import_metadata?.spaces ?? [];
  for (const r of plan.rooms) {
    add("rect", { x: r.x, y: -(r.y + r.h), width: r.w, height: r.h, fill: "#e9f0fb",
      "data-element-kind": "room", "data-element-id": r.id,
      stroke: spaces.length ? "none" : "#8aa0c4", "stroke-width": 0.05 });
    if (!spaces.length) roomLabel(svg, r);
  }
  if (spaces.length) {
    const rooms = new Map(plan.rooms.map(r => [r.id, r]));
    for (const [i, space] of spaces.entries()) {
      const room = space.room_ids.map(id => rooms.get(id)).filter(Boolean)
        .reduce((largest, r) => !largest || r.w * r.h > largest.w * largest.h ? r : largest, null);
      if (room) roomLabel(svg, { ...room, name: space.name || `Espace ${i + 1}` });
    }
  }
  const walls = Object.fromEntries(plan.walls.map((w) => [w.id, w]));
  for (const w of plan.walls)
    add("line", { x1: w.x1, y1: -w.y1, x2: w.x2, y2: -w.y2, stroke: "#1d2330",
      "stroke-width": w.thickness, "data-element-kind": "wall", "data-element-id": w.id });
  for (const o of plan.openings) {
    const w = walls[o.wall_id]; if (!w) continue;
    const L = Math.hypot(w.x2 - w.x1, w.y2 - w.y1) || 1;
    const ux = (w.x2 - w.x1) / L, uy = (w.y2 - w.y1) / L;
    const a = [w.x1 + ux * o.offset, w.y1 + uy * o.offset];
    const b = [a[0] + ux * o.width, a[1] + uy * o.width];
    add("line", { x1: a[0], y1: -a[1], x2: b[0], y2: -b[1], stroke: o.kind === "window" ? "#2aa7e0" : "#d9822b",
      "stroke-width": w.thickness * 0.7, "data-element-kind": "opening", "data-element-id": o.id });
  }
  add("text", { x: x1 + m * 0.6, y: -(y1 + m * 0.4), "font-size": 0.6, "text-anchor": "end" }, "N ↑");
  $("plan-view").replaceChildren(svg);
}

function readPlanField() {
  try { return JSON.parse($("plan-json").value); }
  catch { throw new Error("JSON invalide : vérifiez la syntaxe du plan."); }
}

$("btn-example").onclick = (e) => guarded(e.target, async () => setPlan(await api("/api/plan/example")));
// Enregistre le contenu de la zone « Plan JSON » tel qu'il est affiché, s'il s'agit bien de JSON.
$("btn-save-json").onclick = (e) => guarded(e.target, async () => {
  const text = $("plan-json").value.trim();
  if (!text) throw new Error("Aucun plan à enregistrer : générez, importez ou chargez d'abord un plan.");
  let plan;
  try { plan = JSON.parse(text); } catch { throw new Error("Le texte n'est pas un JSON valide : corrigez-le avant de l'enregistrer."); }
  const link = el("a", { href: URL.createObjectURL(new Blob([JSON.stringify(plan, null, 2)], { type: "application/json" })), download: `${plan?.plan_id || "plan"}.json` });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});
$("btn-validate").onclick = (e) => guarded(e.target, async () => {
  const plan = readPlanField();
  const result = await postJSON("/api/plan/validate?normalized=true", plan);
  setPlan(result.plan);
});
$("plan-file").addEventListener("change", (e) => guarded(null, async () => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    if (file.size > 5 * 1024 * 1024) throw new Error("Fichier trop volumineux (5 Mo maximum).");
    $("plan-json").value = await file.text();
    const result = await postJSON("/api/plan/validate?normalized=true", readPlanField());
    setPlan(result.plan);
    showWarnings(result.warnings);
  } finally {
    e.target.value = ""; // permet de recharger le même fichier après correction
  }
}));
// Message et chronomètre pendant un calcul long ; renvoie la fonction qui les retire.
function showWait(button, box, timer) {
  const label = button.textContent, started = Date.now();
  const tick = () => { timer.textContent = `(${clock(Date.now() - started)})`; };
  button.textContent = "Génération en cours…";
  box.hidden = false;
  tick();
  const id = setInterval(tick, 1000);
  return () => { clearInterval(id); box.hidden = true; button.textContent = label; };
}

$("btn-generate").onclick = (e) => guarded(e.target, async () => {
  const description = $("nl-text").value;
  const options = compliance.requestOptions("generated");
  const site = window.archigenSite?.();
  const stopWait = showWait(e.target, $("gen-status"), $("gen-timer"));
  try {
    const r = await postJSON("/api/plan/generate", {text:description, ...options, ...(site && {site})});
    setPlan(r.plan, {regulation:r.regulation, description, source:"generated"});
    outlinedSite = site ?? null;
    if (site) window.archigenOutline(site);
    showWarnings(r.warnings);
    // Le plan est prêt : la page se place sur le résultat (2D et 3D), pas sur la zone de texte.
    $("results-title").focus({ preventScroll: true });
    $("results-title").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    compliance.showFailure(error.payload, description);
    throw error;
  } finally {
    stopWait();
  }
});
connectPlanImport({ api, setPlan, getPlan: () => currentPlan, showWarnings, showError, compliance });
connectEditor({ getPlan: () => currentPlan, setPlan });

// ---------- thermique ----------
const UNITS = { Relative_Compactness: "", Surface_Area: "m²", Wall_Area: "m²", Roof_Area: "m²", Overall_Height: "m", Glazing_Area: "ratio vitrage/sol" };

function renderThermal(target, r) {
  const wrap = el("div");
  const res = el("div", { class: "results" });
  for (const [label, v] of [["Chauffage", r.heating_load], ["Refroidissement", r.cooling_load]]) {
    const m = el("div", { class: "metric" });
    m.append(el("div", {}, label), el("div", { class: "v" }, v.toFixed(1)), el("div", { class: "u" }, r.unit));
    res.append(m);
  }
  wrap.append(res);
  if (r.source_label) wrap.append(el("p", { class: "muted" }, "Modèle : " + r.source_label));
  if (r.warnings?.length) {
    const ul = el("ul", { class: "warnings" });
    r.warnings.forEach((w) => ul.append(el("li", {}, w)));
    wrap.append(ul);
  }
  const t = el("table");
  t.append(el("tr", {}, ""));
  t.firstChild.replaceChildren(el("th", {}, "Variable UCI"), el("th", {}, "Valeur"));
  for (const [k, v] of Object.entries(r.features)) {
    const tr = el("tr"); tr.append(el("td", {}, k), el("td", {}, String(v))); t.append(tr);
  }
  wrap.append(t, el("p", { class: "muted" }, r.disclaimer));
  $(target).replaceChildren(wrap);
}

$("btn-thermal-plan").onclick = (e) => guarded(e.target, async () => {
  if (!currentPlan) throw new Error("Chargez ou générez d'abord un plan (onglet 1).");
  renderThermal("thermal-result", await postJSON("/api/thermal/predict-plan", currentPlan));
});

const DEFAULTS = { Relative_Compactness: 0.76, Surface_Area: 661.5, Wall_Area: 416.5, Roof_Area: 122.5, Overall_Height: 7, Orientation: 3, Glazing_Area: 0.25, Glazing_Area_Distribution: 1 };
function buildManualForm() {
  const form = $("manual-form");
  for (const [k, v] of Object.entries(DEFAULTS)) {
    const wrap = el("div");
    wrap.append(el("label", { for: "f-" + k }, k + (UNITS[k] ? ` (${UNITS[k]})` : "")));
    const i = el("input", { id: "f-" + k, type: "number", step: "any", value: v, name: k });
    wrap.append(i); form.append(wrap);
  }
}
$("btn-manual").onclick = (e) => guarded(e.target, async () => {
  const data = {};
  for (const k of Object.keys(DEFAULTS)) {
    const v = $("f-" + k).value;
    if (v === "") throw new Error(`Champ vide : ${k}`);
    data[k] = Number(v);
  }
  renderThermal("manual-result", await postJSON("/api/thermal/predict", data));
});

// ---------- qualité du modèle ----------
async function loadMetrics() {
  await guarded(null, async () => {
    const m = await api("/api/thermal/metrics");
    const box = el("div");
    box.append(el("p", { class: "muted" }, `${m.dataset.rows_out} lignes utilisées, ${m.dataset.duplicates} doublons. Validation croisée à ${m.validation.n_splits} plis : moyenne ± écart-type des erreurs sur les plis.`));
    for (const [target, d] of Object.entries(m.targets)) {
      box.append(el("h2", {}, `${target} — modèle retenu : ${d.selected}`));
      const t = el("table");
      const head = el("tr"); ["Modèle", "MAE (moyenne ± écart-type)", "RMSE (moyenne)", "R² (moyenne)"].forEach((h) => head.append(el("th", {}, h)));
      t.append(head);
      for (const [name, r] of Object.entries(d.candidates)) {
        const tr = el("tr", name === d.selected ? { class: "sel" } : {});
        const c = r.cv5;
        [name, `${c.mae.mean.toFixed(2)} ± ${c.mae.std.toFixed(2)}`, c.rmse.mean.toFixed(2), c.r2.mean.toFixed(3)]
          .forEach((v) => tr.append(el("td", {}, v)));
        t.append(tr);
      }
      box.append(t);
    }
    box.append(el("p", { class: "muted" }, m.note));
    $("metrics").replaceChildren(box);
  });
}

buildManualForm();
loadStatus();

const references = { v2: "/assets/examples/residential_v2.json", simple: "/assets/examples/simple_floorplan.json",
  residential: "/assets/examples/residential_floorplan.json", historical: "/api/plan/example" };
let selection = 0;
async function selectReference(key) {
  const request = ++selection;
  if (!Object.hasOwn(references, key)) return;
  const previousPlan = currentPlan;
  const plan = await api(references[key]);
  if (request !== selection || previousPlan !== currentPlan) return;
  setPlan(plan);
  $("viewer-example").value = key;
}
$("viewer-example").addEventListener("change", e => guarded(null, () => selectReference(e.target.value)));
const initialExample = new URLSearchParams(location.search).get("exemple");
if (initialExample) guarded(null, () => selectReference(initialExample));