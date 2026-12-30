// Dessin du « plan d'architecte » en SVG à partir du JSON Plan : murs pleins, portes avec
// débattement, fenêtres, mobilier indicatif, cotes, étiquettes, nord et échelle graphique.
// Tous les styles sont des attributs du SVG : le fichier exporté est autonome.
import { dimensions, doorPath, doorSymbols, fmtM, footprint, furnish, labelSpot, openingSpan, scaleBar, swingBox, toPlan } from "./plan-drawing.js";

const SVGNS = "http://www.w3.org/2000/svg";
const INK = "#16181d", SOFT = "#6f7785", DIM = "#3d4656", FONT = "'Segoe UI', 'Helvetica Neue', Arial, sans-serif";
const MARGIN = { left: 2.0, right: 1.55, top: 1.75, bottom: 2.75 };

export function drawArchitectPlan(plan, { furniture = true } = {}) {
  const svg = document.createElementNS(SVGNS, "svg");
  const add = (tag, attrs, text, parent = svg) => {
    const n = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    parent.append(n);
    return n;
  };
  const group = (name) => add("g", { "data-layer": name });
  const spaces = plan.import_metadata?.spaces ?? [];
  const generated = !spaces.length;            // sinon les rectangles sont des morceaux d'espaces importés
  const furnished = furniture && !plan.import_metadata;   // on ne meuble pas un plan relevé sur une image
  const f = footprint(plan);
  const xs = plan.rooms.flatMap((r) => [r.x, r.x + r.w]), ys = plan.rooms.flatMap((r) => [r.y, r.y + r.h]);
  const box = { x0: Math.min(f.x0, ...xs), y0: Math.min(f.y0, ...ys), x1: Math.max(f.x1, ...xs), y1: Math.max(f.y1, ...ys) };
  const view = { x: box.x0 - MARGIN.left, y: -(box.y1 + MARGIN.top), w: box.x1 - box.x0 + MARGIN.left + MARGIN.right, h: box.y1 - box.y0 + MARGIN.top + MARGIN.bottom };
  svg.setAttribute("xmlns", SVGNS);
  svg.setAttribute("viewBox", `${view.x} ${view.y} ${view.w} ${view.h}`);   // y inversé : nord en haut
  svg.setAttribute("font-family", FONT);
  svg.setAttribute("class", "architect");
  // Seuls les sols sont des <rect> : « #plan-view rect » doit continuer à compter les pièces (tests de la 3D).
  const boxPath = (x, y, w, h, r = 0) => !r ? `M${x},${y}h${w}v${h}h${-w}Z`
    : `M${x + r},${y}h${w - 2 * r}a${r},${r} 0 0 1 ${r},${r}v${h - 2 * r}a${r},${r} 0 0 1 ${-r},${r}h${2 * r - w}a${r},${r} 0 0 1 ${-r},${-r}v${2 * r - h}a${r},${r} 0 0 1 ${r},${-r}Z`;
  add("path", { d: boxPath(view.x, view.y, view.w, view.h), fill: "#fff" });

  // ---- sols ----
  const floors = group("rooms");
  for (const r of plan.rooms)
    add("rect", { x: r.x, y: -(r.y + r.h), width: r.w, height: r.h, fill: "#fff", stroke: "none",
      "data-element-kind": "room", "data-element-id": r.id }, undefined, floors);

  // ---- mobilier ----
  const items = new Map(plan.rooms.map((r) => [r.id, furnished ? furnish(plan, r) : []]));
  const things = group("furniture");
  const look = { fill: "#fff", stroke: SOFT, "stroke-width": 0.022, "stroke-linejoin": "round", "stroke-linecap": "round" };
  for (const r of plan.rooms) for (const it of items.get(r.id)) {
    const g = add("g", { "data-furniture": it.kind, ...look }, undefined, things);
    for (const shape of it.shapes) {
      const s = toPlan(it, shape);
      if (s.shape === "rect") add("path", { d: boxPath(s.x, -(s.y + s.h), s.w, s.h, s.r ? Math.min(s.r, s.w / 2, s.h / 2) : 0) }, undefined, g);
      else if (s.shape === "line") add("line", { x1: s.x1, y1: -s.y1, x2: s.x2, y2: -s.y2 }, undefined, g);
      else if (s.shape === "circle") add("circle", { cx: s.cx, cy: -s.cy, r: s.r }, undefined, g);
      else add("ellipse", { cx: s.cx, cy: -s.cy, rx: s.rx, ry: s.ry }, undefined, g);
    }
  }

  // ---- murs ----
  const wallLayer = group("walls");
  const walls = Object.fromEntries(plan.walls.map((w) => [w.id, w]));
  for (const w of plan.walls)
    add("line", { x1: w.x1, y1: -w.y1, x2: w.x2, y2: -w.y2, stroke: INK, "stroke-width": w.thickness, "stroke-linecap": "square",
      "data-element-kind": "wall", "data-element-id": w.id }, undefined, wallLayer);

  // ---- baies : le mur est ouvert, puis la fenêtre ou la porte est dessinée ----
  const bays = group("openings");
  for (const o of plan.openings) {
    const w = walls[o.wall_id]; if (!w) continue;
    const { a, b, u } = openingSpan(w, o), t = w.thickness / 2, n = [-u[1], u[0]];
    add("line", { x1: a[0], y1: -a[1], x2: b[0], y2: -b[1], stroke: "#fff", "stroke-width": w.thickness + 0.02,
      "data-element-kind": "opening", "data-element-id": o.id, "data-opening-kind": o.kind }, undefined, bays);
    const thin = { stroke: INK, "stroke-width": 0.022 };
    // Tableaux : les deux joues de la baie.
    for (const p of [a, b])
      add("line", { x1: p[0] - n[0] * t, y1: -(p[1] - n[1] * t), x2: p[0] + n[0] * t, y2: -(p[1] + n[1] * t), ...thin, "stroke-width": 0.03 }, undefined, bays);
    if (o.kind === "window")                    // fenêtre : les deux nus du mur et le vitrage dans l'axe
      for (const k of [-t, -t / 3, t / 3, t])
        add("line", { x1: a[0] + n[0] * k, y1: -(a[1] + n[1] * k), x2: b[0] + n[0] * k, y2: -(b[1] + n[1] * k), ...thin, class: "window-line" }, undefined, bays);
  }
  const doors = doorSymbols(plan);
  for (const d of doors) {
    const path = doorPath(d);
    add("path", { d: path.arc, fill: "none", stroke: SOFT, "stroke-width": 0.02, class: "door-arc" }, undefined, bays);
    add("path", { d: path.leaf, fill: "none", stroke: INK, "stroke-width": 0.05, "stroke-linecap": "round", class: "door-leaf", "data-door": d.id }, undefined, bays);
    if (d.exterior) {                           // entrée : flèche pleine à l'extérieur, pointée vers la porte
      const out = [-d.inward[0], -d.inward[1]], tip = d.thickness / 2 + 0.1, back = tip + 0.26, s = [-out[1], out[0]];
      const p = (along, side) => `${d.mid[0] + out[0] * along + s[0] * side},${-(d.mid[1] + out[1] * along + s[1] * side)}`;
      add("polygon", { points: `${p(tip, 0)} ${p(back, 0.14)} ${p(back, -0.14)}`, fill: INK, class: "entrance-mark" }, undefined, bays);
    }
  }

  // ---- étiquettes ----
  const labels = group("labels");
  // Étiquette d'une pièce : nom en capitales puis lignes secondaires, dans une zone libre de la pièce.
  // On réduit, on retire des lignes ou on coupe le nom en deux avant d'accepter de recouvrir un meuble.
  const label = (room, lines, avoid, name) => {
    const [title, size, weight] = lines[0], words = title.split(" "), cut = Math.ceil(words.length / 2);
    const variants = [lines];
    if (words.length > 1 && words.slice(cut).join(" ").length > 2)      // pas de « CHAMBRE / 1 »
      variants.push([[words.slice(0, cut).join(" "), size, weight], [words.slice(cut).join(" "), size, weight], ...lines.slice(1)]);
    const block = (source, scale, extra) => {
      const head = source.length - (lines.length - 1);          // lignes du nom
      const kept = source.slice(0, head + extra).map(([t, s, w], i) => ({ text: t, size: s * scale, weight: w, title: i < head }));
      return { kept, w: Math.max(...kept.map((l) => l.text.length * l.size * 0.6)), h: kept.reduce((sum, l) => sum + l.size * 1.32, 0) };
    };
    const tries = [[1, 2, avoid], [0.86, 2, avoid], [0.74, 2, avoid], [0.74, 1, avoid], [0.62, 1, avoid], [0.62, 0, avoid], [0.5, 0, avoid],
      [0.74, 1, []], [0.58, 1, []], [0.58, 0, []], [0.42, 0, []]];
    let chosen = null, spot = null;
    search: for (const [scale, extra, zones] of tries) for (const source of variants) {
      chosen = block(source, scale, Math.min(extra, lines.length - 1));
      spot = labelSpot(room, chosen.w, chosen.h, zones, 0.06);
      if (spot) break search;
    }
    spot ??= { x: room.x + room.w / 2, y: room.y + room.h / 2 };
    const text = add("text", { "text-anchor": "middle", fill: INK, "aria-label": name, class: "plan-label",
      "paint-order": "stroke", stroke: "#fff", "stroke-width": 0.08, "stroke-linejoin": "round" }, undefined, labels);
    let y = -spot.y - chosen.h / 2;
    chosen.kept.forEach((l, i) => {
      y += l.size * (i ? 1.32 : 1);
      add("tspan", { x: spot.x, y, "font-size": l.size, "font-weight": l.weight, ...(l.title ? { "letter-spacing": l.size * 0.04 } : { fill: DIM }) }, l.text, text);
    });
  };
  if (generated)
    for (const r of plan.rooms) {
      const name = r.name || r.id;
      label(r, [[name.toUpperCase(), 0.25, 600], [`${fmtM(r.w)} × ${fmtM(r.h)} m`, 0.19, 400], [`${(r.w * r.h).toFixed(1).replace(".", ",")} m²`, 0.19, 400]],
        [...items.get(r.id), ...doors.filter((d) => d.room === r.id).map(swingBox)], name);
    }
  else {
    const rooms = new Map(plan.rooms.map((r) => [r.id, r]));
    for (const [i, space] of spaces.entries()) {
      const parts = space.room_ids.map((id) => rooms.get(id)).filter(Boolean);
      const room = parts.reduce((largest, r) => (!largest || r.w * r.h > largest.w * largest.h ? r : largest), null);
      if (!room) continue;
      const name = space.name || `Espace ${i + 1}`, area = parts.reduce((sum, r) => sum + r.w * r.h, 0);
      label(room, [[name.toUpperCase(), 0.25, 600], [`${area.toFixed(1).replace(".", ",")} m²`, 0.19, 400]], [], name);
    }
  }

  // ---- cotes : ligne, lignes d'attache, traits obliques, valeur ----
  const cotes = group("dimensions");
  const line = (x1, y1, x2, y2, width, extra = {}) => add("line", { x1, y1, x2, y2, stroke: DIM, "stroke-width": width, ...extra }, undefined, cotes);
  for (const c of dimensions(plan, { chain: generated })) {
    const h = c.axis === "x", toward = Math.sign(c.at - c.base) || 1, text = fmtM(c.value) + " m";
    const p = (v, across) => (h ? [v, -across] : [across, -v]);
    const [s, e] = [p(c.from, c.at), p(c.to, c.at)];
    line(s[0], s[1], e[0], e[1], 0.018, { class: "dimension", "data-dimension": c.level, "data-side": c.side });
    for (const v of [c.from, c.to]) {
      const [a, b] = [p(v, c.base + toward * 0.12), p(v, c.at + toward * 0.1)];
      line(a[0], a[1], b[0], b[1], 0.012, { class: "dimension-tie" });
      const q = p(v, c.at);
      line(q[0] - 0.085, q[1] + 0.085, q[0] + 0.085, q[1] - 0.085, 0.035, { class: "dimension-tick" });
    }
    const mid = [(s[0] + e[0]) / 2, (s[1] + e[1]) / 2], length = c.to - c.from;
    const size = Math.min(c.level === "overall" ? 0.24 : 0.21, Math.max(0.12, length / (text.length * 0.62)));
    const attrs = { "font-size": size, "text-anchor": "middle", fill: DIM, class: "dimension-text", ...(c.level === "overall" ? { "font-weight": 600 } : {}) };
    if (h) add("text", { x: mid[0], y: mid[1] - 0.09, ...attrs }, text, cotes);
    else add("text", { x: mid[0] - 0.09, y: mid[1], transform: `rotate(-90 ${mid[0] - 0.09} ${mid[1]})`, ...attrs }, text, cotes);
  }

  // ---- nord ----
  const nx = box.x1 + MARGIN.right - 0.6, ny = -(box.y1 + MARGIN.top - 0.75);
  const compass = add("g", { class: "north" });
  add("circle", { cx: nx, cy: ny, r: 0.36, fill: "#fff", stroke: INK, "stroke-width": 0.022 }, undefined, compass);
  add("polygon", { points: `${nx},${ny - 0.34} ${nx + 0.15},${ny + 0.2} ${nx},${ny + 0.08}`, fill: INK }, undefined, compass);
  add("polygon", { points: `${nx},${ny - 0.34} ${nx - 0.15},${ny + 0.2} ${nx},${ny + 0.08}`, fill: "#fff", stroke: INK, "stroke-width": 0.02, "stroke-linejoin": "round" }, undefined, compass);
  add("text", { x: nx, y: ny - 0.46, "font-size": 0.26, "font-weight": 700, "text-anchor": "middle", fill: INK }, "N", compass);

  // ---- échelle graphique ----
  const bar = scaleBar(f.x1 - f.x0), sx = f.x0, sy = -(box.y0 - MARGIN.bottom + 0.55), count = Math.round(bar.length / bar.step);
  const scale = add("g", { class: "scale-bar" });
  for (let i = 0; i < count; i++)
    add("path", { d: boxPath(sx + i * bar.step, sy - 0.09, bar.step, 0.09), fill: i % 2 ? "#fff" : INK, stroke: INK, "stroke-width": 0.016 }, undefined, scale);
  for (let i = 0; i <= count; i++)
    if (i === 0 || i === count || bar.step >= 1 || i % 2 === 0)
      add("text", { x: sx + i * bar.step, y: sy - 0.17, "font-size": 0.17, "text-anchor": "middle", fill: DIM },
        `${String(Math.round(i * bar.step * 100) / 100).replace(".", ",")}${i === count ? " m" : ""}`, scale);
  return svg;
}

// SVG autonome (texte) du plan affiché, à la largeur demandée en pixels.
export function serializePlan(svg, width = 1600) {
  const copy = svg.cloneNode(true), [, , w, h] = svg.getAttribute("viewBox").split(/\s+/).map(Number);
  copy.setAttribute("width", width);
  copy.setAttribute("height", Math.round((width * h) / w));
  copy.removeAttribute("style");
  copy.querySelectorAll("[data-editor]").forEach((n) => n.remove());
  copy.querySelectorAll("[data-compliance]").forEach((n) => n.removeAttribute("data-compliance"));
  return { text: '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(copy), width, height: Math.round((width * h) / w) };
}