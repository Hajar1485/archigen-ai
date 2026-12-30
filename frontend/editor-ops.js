// Opérations géométriques pures de l'éditeur (mètres). Chaque fonction modifie une copie du plan.
const E = 0.02, near = (a, b) => Math.abs(a - b) < E;
export const round = (v, s = 0.01) => +(Math.round(v / s) * s).toFixed(3);
export const clone = (p) => JSON.parse(JSON.stringify(p));
export const axisOf = (w) => (near(w.x1, w.x2) ? "x" : "y");            // coordonnée constante
export const length = (w) => Math.hypot(w.x2 - w.x1, w.y2 - w.y1);
const span = (w) => (axisOf(w) === "x" ? [w.y1, w.y2] : [w.x1, w.x2]).sort((a, b) => a - b);
const uid = (p) => p + Math.random().toString(36).slice(2, 8);

export function fitOpenings(plan) {
  for (const o of plan.openings) {
    const w = plan.walls.find((v) => v.id === o.wall_id); if (!w) continue;
    o.width = round(Math.min(o.width, Math.max(0.3, length(w) - 0.02)));
    o.offset = round(Math.max(0, Math.min(o.offset, length(w) - o.width)));
  }
}

// Change une baie de mur : elle se centre sur le point visé.
export function moveOpening(plan, id, x, y) {
  const o = plan.openings.find((v) => v.id === id);
  let best = null;
  for (const w of plan.walls) {
    const L = length(w), ux = (w.x2 - w.x1) / L, uy = (w.y2 - w.y1) / L;
    const t = Math.max(0, Math.min(L, (x - w.x1) * ux + (y - w.y1) * uy)), d = Math.hypot(x - w.x1 - t * ux, y - w.y1 - t * uy);
    if (L >= o.width && (!best || d < best.d)) best = { w, t, d, L };
  }
  if (!best) return;
  if (best.w.id !== o.wall_id) o.connected_room_ids = [];
  o.wall_id = best.w.id;
  o.offset = round(Math.max(0, Math.min(best.L - o.width, best.t - o.width / 2)));
}

// Déplace un mur et ses prolongements ; les pièces, angles et baies liés suivent.
export function moveWall(plan, id, d) {
  const w = plan.walls.find((v) => v.id === id), a = axisOf(w), b = a === "x" ? "y" : "x", c = w[a + 1];
  let [lo, hi] = span(w);
  const chain = new Set([w]);
  for (let grew = true; grew;) {
    grew = false;
    for (const v of plan.walls) {
      const [s, t] = span(v);
      if (!chain.has(v) && axisOf(v) === a && near(v[a + 1], c) && s <= hi + E && t >= lo - E) {
        chain.add(v); lo = Math.min(lo, s); hi = Math.max(hi, t); grew = true;
      }
    }
  }
  const size = a === "x" ? "w" : "h", other = a === "x" ? "h" : "w";
  for (const r of plan.rooms) {
    if (r[b] > hi || r[b] + r[other] < lo) continue;
    if (Math.abs(r[a] - c - w.thickness / 2) < 0.11) { r[a] = round(r[a] + d); r[size] = round(r[size] - d); }
    else if (Math.abs(c - r[a] - r[size] - w.thickness / 2) < 0.11) r[size] = round(r[size] + d);
  }
  for (const v of plan.walls) {
    if (chain.has(v) || axisOf(v) === a) continue;
    for (const n of [1, 2]) {
      if (!near(v[a + n], c) || v[b + n] < lo - E || v[b + n] > hi + E) continue;
      if (n === 1) for (const o of plan.openings.filter((o) => o.wall_id === v.id))
        o.offset = round(o.offset - d * Math.sign(v[a + 2] - v[a + 1]));
      v[a + n] = round(v[a + n] + d);
    }
  }
  for (const v of chain) { v[a + 1] = round(v[a + 1] + d); v[a + 2] = round(v[a + 2] + d); }
  fitOpenings(plan);
}

export function resizeRoom(plan, id, key, value) {          // key : "w" (bord est) ou "h" (bord nord)
  const r = plan.rooms.find((v) => v.id === id), a = key === "w" ? "x" : "y", b = a === "x" ? "y" : "x";
  const edge = r[a] + r[key], d = value - r[key];
  const wall = plan.walls.find((w) => axisOf(w) === a && Math.abs(w[a + 1] - edge - w.thickness / 2) < 0.11
    && span(w)[0] < r[b] + r[key === "w" ? "h" : "w"] && span(w)[1] > r[b]);
  if (wall) moveWall(plan, wall.id, d); else r[key] = round(value);
}

export function addWall(plan, x1, y1, x2, y2, exterior = false) {
  if (Math.abs(x2 - x1) >= Math.abs(y2 - y1)) y2 = y1; else x2 = x1;
  plan.walls.push({ id: uid("w"), x1, y1, x2, y2, thickness: exterior ? 0.2 : 0.12, exterior, adjacent_room_ids: [] });
}

export function addRoom(plan, x1, y1, x2, y2) {
  const x = Math.min(x1, x2), y = Math.min(y1, y2), X = Math.max(x1, x2), Y = Math.max(y1, y2), t = 0.06;
  plan.rooms.push({ id: uid("r"), name: "Nouvelle pièce", type: "other", x: round(x + t), y: round(y + t), w: round(X - x - 2 * t), h: round(Y - y - 2 * t) });
  for (const s of [[x, y, X, y], [X, y, X, Y], [x, Y, X, Y], [x, y, x, Y]]) {
    const n = { x1: s[0], y1: s[1], x2: s[2], y2: s[3] }, a = axisOf(n), [lo, hi] = span(n);
    if (!plan.walls.some((w) => axisOf(w) === a && near(w[a + 1], n[a + 1]) && span(w)[0] <= lo + E && span(w)[1] >= hi - E)) addWall(plan, ...s);
  }
}

export function addOpening(plan, wallId, kind, at) {
  const w = plan.walls.find((v) => v.id === wallId), width = Math.min(kind === "door" ? 0.9 : 1.2, length(w) - 0.1);
  const o = { id: uid("o"), wall_id: wallId, width: round(width), connected_room_ids: [],
    offset: round(Math.max(0, Math.min(at - width / 2, length(w) - width))) };
  setKind(o, kind); plan.openings.push(o);
}
export function setKind(o, kind) { Object.assign(o, { kind, height: kind === "window" ? 1.2 : 2.1, sill: kind === "window" ? 0.9 : 0 }); }

export function remove(plan, type, id) {
  if (type === "opening") plan.openings = plan.openings.filter((o) => o.id !== id);
  if (type === "wall") { plan.walls = plan.walls.filter((w) => w.id !== id); plan.openings = plan.openings.filter((o) => o.wall_id !== id); }
  if (type === "room") {
    plan.rooms = plan.rooms.filter((r) => r.id !== id);
    for (const w of [...plan.walls]) {
      const had = w.adjacent_room_ids ?? [];
      w.adjacent_room_ids = had.filter((v) => v !== id);
      if (had.length && !w.adjacent_room_ids.length) remove(plan, "wall", w.id);
    }
    for (const o of plan.openings) o.connected_room_ids = (o.connected_room_ids ?? []).filter((v) => v !== id);
  }
}

// Liste des problèmes ; l'éditeur refuse ceux qu'une modification introduit.
export function problems(plan) {
  const out = [];
  plan.rooms.forEach((r, i) => {
    if (!(r.w >= 0.5 && r.h >= 0.5)) out.push(`Pièce trop petite : ${r.name}`);
    for (const s of plan.rooms.slice(i + 1))
      if (Math.min(r.x + r.w, s.x + s.w) - Math.max(r.x, s.x) > E && Math.min(r.y + r.h, s.y + s.h) - Math.max(r.y, s.y) > E)
        out.push(`Pièces superposées : ${r.name} / ${s.name}`);
  });
  for (const w of plan.walls) if (length(w) < 0.1 || !(w.thickness > 0)) out.push(`Mur invalide ${w.id}`);
  plan.openings.forEach((o, i) => {
    const w = plan.walls.find((v) => v.id === o.wall_id);
    if (!w || o.offset < -E || !(o.width >= 0.3) || o.offset + o.width > length(w) + E) out.push(`Baie hors du mur ${o.id}`);
    for (const p of plan.openings.slice(i + 1))
      if (p.wall_id === o.wall_id && Math.min(o.offset + o.width, p.offset + p.width) - Math.max(o.offset, p.offset) > E) out.push(`Baies superposées ${o.id}/${p.id}`);
  });
  return out;
}
