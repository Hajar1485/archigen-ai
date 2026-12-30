// Mode Édition : outils, historique, propriétés, zoom. Le rendu reste celui de plan-render.js.
import * as G from "./editor-ops.js";
import { drawArchitectPlan } from "./plan-render.js";

export function connectEditor({ getPlan, setPlan }) {
  const view = document.getElementById("plan-view"), bar = document.createElement("div"), props = document.createElement("div");
  let on = false, tool = "select", sel = null, past = [], future = [], own = null, drag = null, z = 1, px = 0, py = 0, dirty = false;
  bar.className = "editor-bar"; props.className = "editor-props"; view.before(bar, props);
  const button = (text, fn, parent = bar) => { const b = document.createElement("button"); b.type = "button"; b.textContent = text; b.className = "secondary"; b.onclick = fn; parent.append(b); return b; };
  const mode = button("Mode Édition", () => {
    on = !on; sel = null;
    const style = document.getElementById("plan-style");
    if (on && style.value !== "architecte") { style.value = "architecte"; style.dispatchEvent(new Event("change")); }
    refresh();
  });
  const tools = document.createElement("span"); bar.append(tools);
  const names = { select: "Sélection", wall: "Cloison", outer: "Mur extérieur", room: "Pièce", door: "Porte", window: "Fenêtre", measure: "Mesurer" };
  const toolButtons = Object.entries(names).map(([k, t]) => [k, button(t, () => { tool = k; refresh(); }, tools)]);
  const undo = button("← Annuler", () => step(past, future), tools), redo = button("→ Rétablir", () => step(future, past), tools);
  button("+", () => zoom(1.25), tools); button("−", () => zoom(0.8), tools);
  button("Ajuster / 100 %", () => { z = 1; px = py = 0; place(); }, tools);
  const grid = document.createElement("select"); grid.title = "Pas de la grille";
  for (const s of [0.1, 0.05, 0.5, 1]) grid.add(new Option(`Pas ${s} m`, s));
  tools.append(grid);
  button("Enregistrer (JSON)", () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(getPlan(), null, 2)], { type: "application/json" }));
    a.download = "plan-modifie.json"; a.click(); URL.revokeObjectURL(a.href); dirty = false;
  }, tools);
  const info = document.createElement("small"); tools.append(info);

  function show(plan) { own = plan; setPlan(plan); refresh(); }
  function commit(change) {
    const before = getPlan(), next = G.clone(before);
    change(next);
    const known = new Set(G.problems(before)), bad = G.problems(next).filter((m) => !known.has(m));
    if (bad.length) { refresh(); info.textContent = "Refusé : " + bad[0]; return; }
    if (JSON.stringify(next) === JSON.stringify(before)) return refresh();
    past.push(before); future = []; dirty = true; show(next);
  }
  function step(from, to) { if (!from.length) return; to.push(getPlan()); sel = null; dirty = true; show(from.pop()); }

  const svg = () => view.querySelector("svg");
  const place = () => { const s = svg(); if (s) s.style.transform = `translate(${px}px,${py}px) scale(${z})`; };
  const zoom = (k) => { z = Math.min(8, Math.max(0.3, z * k)); place(); };
  const find = (plan) => sel && plan[sel.type + "s"].find((v) => v.id === sel.id);
  const ends = (plan, o) => { const w = plan.walls.find((v) => v.id === o.wall_id), L = G.length(w); return [o.offset, o.offset + o.width].map((d) => [w.x1 + (w.x2 - w.x1) * d / L, w.y1 + (w.y2 - w.y1) * d / L]); };
  function mark(d, attrs = {}) {
    const n = document.createElementNS("http://www.w3.org/2000/svg", "path");
    for (const [k, v] of Object.entries({ d, "data-editor": 1, fill: "none", stroke: "#1f6feb", "stroke-width": 0.08, ...attrs })) n.setAttribute(k, v);
    svg()?.append(n);
  }
  function highlight(plan) {
    place();
    const e = on && find(plan); if (!e) return;
    if (sel.type === "room") return mark(`M${e.x},${-e.y}h${e.w}v${-e.h}h${-e.w}Z`);
    const [a, b] = sel.type === "wall" ? [[e.x1, e.y1], [e.x2, e.y2]] : ends(plan, e);
    mark(`M${a[0]},${-a[1]}L${b[0]},${-b[1]}`);
    for (const [x, y] of [a, b]) mark(`M${x},${-y}h0`, { "stroke-width": 0.3, "stroke-linecap": "round" });
  }

  function field(label, value, apply) {
    const l = document.createElement("label"), i = document.createElement("input");
    i.type = typeof value === "number" ? "number" : "text"; i.step = "0.05"; i.value = value;
    i.onchange = () => { const v = i.type === "number" ? Number(i.value) : i.value.trim(); if (v !== "") commit((p) => apply(find(p), v, p)); };
    l.append(label, i); props.append(l);
  }
  function panel(plan) {
    props.replaceChildren();
    const e = on && find(plan);
    if (on && !e) props.append("Cliquez sur une pièce, un mur, une porte ou une fenêtre pour la modifier.");
    if (!e) return;
    if (sel.type === "room") {
      for (const [text, key, d] of [["↔ Agrandir", "w", 0.25], ["↔ Réduire", "w", -0.25], ["↕ Agrandir", "h", 0.25], ["↕ Réduire", "h", -0.25]])
        button(text, () => commit((p) => G.resizeRoom(p, e.id, key, G.round(e[key] + d))), props);
      field("Nom", e.name, (r, v, p) => { r.name = v; for (const s of p.import_metadata?.spaces ?? []) if (s.room_ids.includes(r.id)) s.name = v; });
      field("Largeur (m)", e.w, (r, v, p) => G.resizeRoom(p, r.id, "w", v));
      field("Longueur (m)", e.h, (r, v, p) => G.resizeRoom(p, r.id, "h", v));
      props.append(`Surface : ${(e.w * e.h).toFixed(2)} m²`);
    } else if (sel.type === "wall") {
      field("Longueur (m)", G.round(G.length(e)), (w, v) => { const k = v / G.length(w); w.x2 = G.round(w.x1 + (w.x2 - w.x1) * k); w.y2 = G.round(w.y1 + (w.y2 - w.y1) * k); });
      // les baies suivent la nouvelle longueur
      props.lastChild.querySelector("input").addEventListener("change", () => commit(G.fitOpenings));
      field("Épaisseur (m)", e.thickness, (w, v) => { w.thickness = v; });
      button(e.exterior ? "Type : extérieur" : "Type : cloison", () => commit((p) => { const w = find(p); w.exterior = !w.exterior; }), props);
    } else {
      field("Largeur (m)", e.width, (o, v) => { o.width = v; });
      field("Position (m)", e.offset, (o, v) => { o.offset = v; });
      button(e.kind === "door" ? "Convertir en fenêtre" : "Convertir en porte", () => commit((p) => G.setKind(find(p), e.kind === "door" ? "window" : "door")), props);
    }
    button("Supprimer", () => del(), props);
  }
  function del() { if (!sel) return; const { type, id } = sel; sel = null; commit((p) => G.remove(p, type, id)); }
  function refresh() {
    tools.hidden = !on; mode.textContent = on ? "Quitter l’édition" : "Mode Édition";
    view.classList.toggle("editing", on);
    for (const [k, b] of toolButtons) b.classList.toggle("active", k === tool);
    undo.disabled = !past.length; redo.disabled = !future.length; info.textContent = "";
    if (!on) { z = 1; px = py = 0; }
    const plan = getPlan();
    if (!plan) return;
    svg()?.querySelectorAll("[data-editor]").forEach((n) => n.remove());
    highlight(plan); panel(plan);
  }

  function hit(plan, x, y) {
    const dist = (a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], t = Math.max(0, Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy || 1))); return Math.hypot(x - a[0] - t * dx, y - a[1] - t * dy); };
    const o = plan.openings.find((o) => dist(...ends(plan, o)) < 0.2);
    if (o) return { type: "opening", id: o.id };
    const w = plan.walls.find((w) => dist([w.x1, w.y1], [w.x2, w.y2]) < 0.18);
    if (w) return { type: "wall", id: w.id };
    const r = plan.rooms.find((r) => x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h);
    return r ? { type: "room", id: r.id } : null;
  }
  view.addEventListener("pointerdown", (ev) => {
    const plan = getPlan(); if (!on || !plan || !svg()) return;
    const m = svg().getScreenCTM().inverse(), s = Number(grid.value);
    const at = (e) => { const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m); return [p.x, -p.y]; };
    const raw = at(ev), snap = (p) => p.map((v) => G.round(v, s));
    if (tool === "door" || tool === "window") {
      const h = hit(plan, ...raw), w = h?.type === "wall" && plan.walls.find((v) => v.id === h.id);
      if (w) commit((p) => G.addOpening(p, w.id, tool, Math.hypot(raw[0] - w.x1, raw[1] - w.y1)));
      return;
    }
    if (tool === "select") { sel = hit(plan, ...raw); refresh(); }
    drag = { at, raw, snap, s, cx: ev.clientX - px, cy: ev.clientY - py, plan, change: null };
    view.setPointerCapture(ev.pointerId);
  });
  view.addEventListener("pointermove", (ev) => {
    if (!drag) return;
    const { at, raw, snap, s, plan } = drag, now = at(ev);
    if (Math.hypot(now[0] - raw[0], now[1] - raw[1]) < 0.05) return;
    const [a, b] = [snap(raw), snap(now)], text = (v) => v.toFixed(2) + " m";
    if (tool === "select") {
      if (!sel || sel.type === "room") { px = ev.clientX - drag.cx; py = ev.clientY - drag.cy; return place(); }
      const e = find(plan), w = sel.type === "wall" ? e : plan.walls.find((v) => v.id === e.wall_id), axis = G.axisOf(w), k = axis === "x" ? 0 : 1;
      if (sel.type === "wall") {
        const d = G.round(now[k] - raw[k], s);
        drag.change = d ? (p) => G.moveWall(p, e.id, d) : null;
        info.textContent = `Déplacement : ${text(d)}`;
      } else {
        drag.change = (p) => G.moveOpening(p, e.id, now[0], now[1]);
        info.textContent = "Glissez la baie vers n’importe quel mur";
      }
      const preview = G.clone(plan); drag.change?.(preview);
      view.replaceChildren(drawArchitectPlan(preview, { furniture: document.getElementById("plan-furniture").checked })); highlight(preview);
    } else {
      svg().querySelectorAll("[data-editor]").forEach((n) => n.remove());
      const box = tool === "room";
      mark(box ? `M${a[0]},${-a[1]}H${b[0]}V${-b[1]}H${a[0]}Z` : `M${a[0]},${-a[1]}L${b[0]},${-b[1]}`);
      info.textContent = box ? `${text(Math.abs(b[0] - a[0]))} × ${text(Math.abs(b[1] - a[1]))}` : text(Math.hypot(b[0] - a[0], b[1] - a[1]));
      if (tool !== "measure") drag.change = (p) => box ? G.addRoom(p, ...a, ...b) : G.addWall(p, ...a, ...b, tool === "outer");
    }
  });
  view.addEventListener("pointerup", () => { const c = drag?.change; drag = null; if (c) commit(c); });
  view.addEventListener("pointercancel", () => { drag = null; });
  view.addEventListener("wheel", (e) => { if (on) { e.preventDefault(); zoom(e.deltaY < 0 ? 1.1 : 0.9); } }, { passive: false });
  document.addEventListener("keydown", (e) => {
    if (!on || e.target.matches("input, textarea, select")) return;
    const k = e.key.toLowerCase();
    if (e.ctrlKey && (k === "y" || (k === "z" && e.shiftKey))) step(future, past);
    else if (e.ctrlKey && k === "z") step(past, future);
    else if (k === "delete") del();
    else return;
    e.preventDefault();
  });
  // Un plan venu d'ailleurs (génération, import) réinitialise l'historique.
  document.addEventListener("plan-changed", (e) => {
    if (e.detail !== own) { past = []; future = []; sel = null; dirty = false; }
    refresh();
  });
  document.addEventListener("plan-redrawn", refresh);
  window.addEventListener("beforeunload", (e) => { if (dirty) e.preventDefault(); });
  refresh();
}
