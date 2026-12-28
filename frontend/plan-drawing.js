// Plan d'architecte : calculs purs (testables sans navigateur) à partir du JSON Plan.
// Repère du plan : mètres, x vers l'est, y vers le nord. Les pièces sont des rectangles intérieurs.
const CIRCULATION = new Set(["corridor", "hall", "entrance"]);
const EPS = 0.05;
const SIDES = ["W", "E", "N", "S"];
export const fmtM = (v) => v.toFixed(2).replace(".", ",");

// Extrémités d'une baie sur l'axe de son mur, et direction unitaire du mur.
export function openingSpan(wall, opening) {
  const L = Math.hypot(wall.x2 - wall.x1, wall.y2 - wall.y1) || 1;
  const u = [(wall.x2 - wall.x1) / L, (wall.y2 - wall.y1) / L];
  const a = [wall.x1 + u[0] * opening.offset, wall.y1 + u[1] * opening.offset];
  return { a, b: [a[0] + u[0] * opening.width, a[1] + u[1] * opening.width], u };
}

const centre = (r) => [r.x + r.w / 2, r.y + r.h / 2];
const wallsById = (plan) => new Map(plan.walls.map((w) => [w.id, w]));

// Porte battante : charnière, vantail ouvert à 90° et arc de débattement. Elle s'ouvre dans la
// pièce desservie (pas dans le couloir), charnière du côté du mur le plus proche.
export function doorSymbols(plan) {
  const walls = wallsById(plan), rooms = new Map(plan.rooms.map((r) => [r.id, r]));
  const out = [];
  for (const o of plan.openings) {
    const wall = walls.get(o.wall_id);
    if (o.kind !== "door" || !wall) continue;
    const linked = (o.connected_room_ids ?? []).map((id) => rooms.get(id)).filter(Boolean);
    const room = linked.find((r) => !CIRCULATION.has(r.type)) ?? linked[0];
    if (!room) continue;
    const { a, b, u } = openingSpan(wall, o), c = centre(room);
    let n = [-u[1], u[0]];
    if ((c[0] - a[0]) * n[0] + (c[1] - a[1]) * n[1] < 0) n = [-n[0], -n[1]];
    // Charnière : extrémité la plus proche d'un bord de la pièce, le long du mur.
    const along = (p) => p[0] * u[0] + p[1] * u[1];
    const ends = [along([room.x, room.y]), along([room.x + room.w, room.y + room.h])];
    const gap = (p) => Math.min(...ends.map((e) => Math.abs(along(p) - e)));
    const [hingeAxis, closedAxis] = gap(a) <= gap(b) ? [a, b] : [b, a];
    const t = wall.thickness / 2, face = (p) => [p[0] + n[0] * t, p[1] + n[1] * t];
    const hinge = face(hingeAxis), closed = face(closedAxis);
    out.push({ id: o.id, room: room.id, exterior: linked.length === 1 && Boolean(wall.exterior), inward: n,
      mid: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], thickness: wall.thickness,
      hinge, closed, leaf: [hinge[0] + n[0] * o.width, hinge[1] + n[1] * o.width], radius: o.width });
  }
  return out;
}

// Carré balayé par le vantail d'une porte, dans la pièce où elle s'ouvre.
export function swingBox(d) {
  const xs = [d.hinge[0], d.leaf[0], d.closed[0]], ys = [d.hinge[1], d.leaf[1], d.closed[1]];
  const x = Math.min(...xs), y = Math.min(...ys);
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
}

// Tracé SVG (y inversé) du vantail et de l'arc d'une porte.
export function doorPath(d) {
  const s = (p) => [p[0], -p[1]], [h, l, c] = [s(d.hinge), s(d.leaf), s(d.closed)];
  const cross = (l[0] - h[0]) * (c[1] - h[1]) - (l[1] - h[1]) * (c[0] - h[0]);
  const f = (p) => `${p[0].toFixed(3)} ${p[1].toFixed(3)}`;
  return { leaf: `M ${f(h)} L ${f(l)}`, arc: `M ${f(l)} A ${d.radius} ${d.radius} 0 0 ${cross > 0 ? 1 : 0} ${f(c)}` };
}

const hit = (p, q, gap = 0) => p.x < q.x + q.w + gap && q.x < p.x + p.w + gap && p.y < q.y + q.h + gap && q.y < p.y + p.h + gap;

// Baies d'une pièce : nature, mur de la pièce (N, S, E, O) et étendue le long de ce mur.
export function roomOpenings(plan, room) {
  const walls = wallsById(plan), out = [];
  for (const o of plan.openings) {
    const wall = walls.get(o.wall_id);
    if (!wall || !(o.connected_room_ids ?? []).includes(room.id)) continue;
    const { a, b } = openingSpan(wall, o);
    if (Math.abs(a[1] - b[1]) < 1e-6)            // mur horizontal
      out.push({ kind: o.kind, side: a[1] > room.y + room.h / 2 ? "N" : "S", from: Math.min(a[0], b[0]), width: o.width });
    else if (Math.abs(a[0] - b[0]) < 1e-6)       // mur vertical
      out.push({ kind: o.kind, side: a[0] > room.x + room.w / 2 ? "E" : "W", from: Math.min(a[1], b[1]), width: o.width });
  }
  return out;
}

// Zones à laisser libres dans une pièce : devant chaque porte ou passage qui la dessert.
export function doorZones(plan, room) {
  return roomOpenings(plan, room).filter((o) => o.kind !== "window").map((o) => {
    const depth = Math.max(o.width, 0.9) + 0.1, span = o.width + 2 * EPS;
    if (o.side === "N" || o.side === "S")
      return { x: o.from - EPS, y: o.side === "N" ? room.y + room.h - depth : room.y, w: span, h: depth };
    return { x: o.side === "E" ? room.x + room.w - depth : room.x, y: o.from - EPS, w: depth, h: span };
  });
}

// ---------- mobilier ----------

// Emprise d'un meuble adossé au mur `side` : w le long du mur depuis `start`, d vers l'intérieur.
function slot(room, side, start, w, d, off = 0.04) {
  return side === "S" ? { x: room.x + start, y: room.y + off, w, h: d, side }
    : side === "N" ? { x: room.x + start, y: room.y + room.h - off - d, w, h: d, side }
    : side === "W" ? { x: room.x + off, y: room.y + start, w: d, h: w, side }
    : { x: room.x + room.w - off - d, y: room.y + start, w: d, h: w, side };
}
const inside = (room, r) => r.x >= room.x - 1e-9 && r.y >= room.y - 1e-9 && r.x + r.w <= room.x + room.w + 1e-9 && r.y + r.h <= room.y + room.h + 1e-9;
const wallLength = (room, side) => (side === "N" || side === "S" ? room.w : room.h);
const roomDepth = (room, side) => (side === "N" || side === "S" ? room.h : room.w);

// Place un meuble : murs classés (sans porte, sans fenêtre si `avoidWindow`, avec du recul devant),
// puis position le long du mur (`positions` : centre, début, fin). Première place libre retenue.
function place(ctx, w, d, { avoidWindow = false, positions = ["centre", "start", "end"], clearance = 0.6, longest = false, sides = SIDES } = {}) {
  const { room, blocked, use } = ctx, m = 0.04;
  const ranked = sides.filter((s) => w + 2 * m <= wallLength(room, s) && d + m <= roomDepth(room, s)).map((s) => ({
    side: s,
    cost: (use[s].door ? 2 : 0) + (avoidWindow && use[s].window ? 1 : 0) + (roomDepth(room, s) - d < clearance ? 2 : 0)
      - (longest ? wallLength(room, s) / 100 : 0),
  })).sort((p, q) => p.cost - q.cost);
  for (const { side } of ranked) {
    const length = wallLength(room, side);
    // Positions demandées d'abord, puis les quarts du mur : une place libre vaut mieux que pas de meuble.
    const fractions = [...positions.map((p) => ({ centre: 0.5, start: 0, end: 1 })[p]), ...(positions.length > 1 ? [0.25, 0.75] : [])];
    for (const fraction of fractions) {
      const start = m + fraction * (length - w - 2 * m);
      const rect = slot(room, side, start, w, d);
      if (blocked.some((b) => hit(rect, b, 0.03))) continue;
      blocked.push(rect);
      return { ...rect, start };
    }
  }
  return null;
}
// Place un meuble à un endroit précis (en face d'un autre, par exemple), s'il est libre.
function placeAt(ctx, side, start, w, d, off) {
  const rect = slot(ctx.room, side, start, w, d, off);
  if (!inside(ctx.room, rect) || ctx.blocked.some((b) => hit(rect, b, 0.03))) return null;
  ctx.blocked.push(rect);
  return { ...rect, start };
}

// Formes d'un meuble dans son repère local : u le long du mur, v vers l'intérieur de la pièce.
const R = (u, v, w, d, r = 0) => ({ shape: "rect", u, v, w, d, r });
const C = (u, v, r) => ({ shape: "circle", u, v, r });
const E = (u, v, ru, rv) => ({ shape: "ellipse", u, v, ru, rv });
const L = (u, v, u2, v2) => ({ shape: "line", u, v, u2, v2 });
const chairs = (u0, span, n, v) => Array.from({ length: n }, (_, i) => R(u0 + (span * (i + 0.5)) / n - 0.21, v, 0.42, 0.38, 0.09));
const CATALOGUE = {
  // Lit : tête contre le mur, oreillers, couette rabattue ; `side` = largeur d'un chevet de chaque côté.
  bed: (w, d, side = 0) => {
    const b = w - 2 * side, pillows = b > 1.2
      ? [R(side + 0.1, 0.16, b / 2 - 0.15, 0.36, 0.07), R(side + b / 2 + 0.05, 0.16, b / 2 - 0.15, 0.36, 0.07)]
      : [R(side + 0.1, 0.16, b - 0.2, 0.36, 0.07)];
    return [R(side, 0, b, d, 0.04), R(side, 0, b, 0.08), ...pillows, R(side + 0.03, 0.62, b - 0.06, d - 0.65, 0.05), L(side + 0.03, 0.88, side + b - 0.03, 0.88),
      ...(side ? [R(0, 0.03, side - 0.06, 0.42, 0.03), C((side - 0.06) / 2, 0.24, 0.09), R(w - side + 0.06, 0.03, side - 0.06, 0.42, 0.03), C(w - (side - 0.06) / 2, 0.24, 0.09)] : [])];
  },
  // Penderie : tringle et cintres.
  wardrobe: (w, d) => { const n = Math.round(w / 0.22);
    return [R(0, 0, w, d), L(0.06, d / 2, w - 0.06, d / 2), ...Array.from({ length: n }, (_, i) => L(((i + 0.5) * w) / n - 0.025, d * 0.2, ((i + 0.5) * w) / n + 0.025, d * 0.8))]; },
  sofa: (w) => { const n = w >= 2 ? 3 : 2, seat = (w - 0.36) / n;
    return [R(0, 0, w, 0.9, 0.08), R(0, 0, w, 0.22, 0.06), R(0, 0.22, 0.18, 0.68, 0.06), R(w - 0.18, 0.22, 0.18, 0.68, 0.06),
      ...Array.from({ length: n - 1 }, (_, i) => L(0.18 + seat * (i + 1), 0.22, 0.18 + seat * (i + 1), 0.9))]; },
  table: (w, d) => [R(0, 0, w, d, 0.05)],
  tv: (w, d) => [R(0, 0, w, d, 0.02), R(w * 0.14, d * 0.3, w * 0.72, 0.06)],
  // Table à manger au centre de son emprise, `n` chaises de chaque côté.
  dining: (w, d, n = 2) => [...chairs(0.35, w - 0.7, n, 0.04), ...chairs(0.35, w - 0.7, n, d - 0.42), R(0.35, 0.36, w - 0.7, d - 0.72, 0.05)],
  // Plan de travail : réfrigérateur, évier à deux bacs, plaque de cuisson, selon la longueur disponible.
  counter: (w, d) => {
    const out = [R(0, 0, w, d)], fridge = w >= 2.5 ? 0.62 : 0;
    if (fridge) out.push(R(0, 0, fridge, d), L(0, 0, fridge, d), L(0, d, fridge, 0));
    const sink = w >= 1.9 ? 0.8 : 0.5, su = fridge + 0.14;
    out.push(R(su, 0.1, sink, 0.42, 0.05), C(su + sink / 2, 0.06, 0.03));
    if (sink > 0.6) out.push(L(su + sink / 2, 0.1, su + sink / 2, 0.52));
    if (w >= 1.5) {
      const hu = w - 0.72;
      out.push(R(hu, 0.06, 0.6, 0.5, 0.03), ...[[0.16, 0.19], [0.44, 0.19], [0.16, 0.43], [0.44, 0.43]].map(([du, dv], i) => C(hu + du, dv, i % 2 ? 0.075 : 0.095)));
    }
    return out;
  },
  toilet: () => [R(0, 0, 0.4, 0.19, 0.03), E(0.2, 0.44, 0.18, 0.25), E(0.2, 0.46, 0.11, 0.17)],
  basin: (w, d) => [R(0, 0, w, d, 0.04), E(w / 2, d * 0.56, w * 0.32, d * 0.3), C(w / 2, 0.07, 0.025)],
  shower: (w, d) => [R(0, 0, w, d), L(0, 0, w, d), L(0, d, w, 0), C(w / 2, d / 2, 0.05)],
  bath: (w, d) => [R(0, 0, w, d, 0.05), R(0.07, 0.07, w - 0.14, d - 0.14, Math.min(0.24, (d - 0.14) / 2)), C(w - 0.3, d / 2, 0.035), C(0.13, d / 2, 0.03)],
  desk: (w) => [R(0, 0, w, 0.55, 0.02), R(w / 2 - 0.19, 0.12, 0.38, 0.26, 0.02), R(w / 2 - 0.22, 0.64, 0.44, 0.42, 0.11)],
  plant: () => [C(0.25, 0.25, 0.21), C(0.25, 0.25, 0.11), C(0.25, 0.25, 0.03)],
};
const item = (kind, rect, w, d, extra) => rect && { kind, ...rect, shapes: CATALOGUE[kind](w, d, extra) };

// Mobilier indicatif d'une pièce selon son type, hors des zones de porte. Liste de meubles :
// emprise (x, y, w, h), mur d'appui (side) et formes dans le repère local.
export function furnish(plan, room) {
  const openings = roomOpenings(plan, room);
  const use = Object.fromEntries(SIDES.map((s) => [s, {
    door: openings.some((o) => o.side === s && o.kind !== "window"), window: openings.some((o) => o.side === s && o.kind === "window") }]));
  const ctx = { room, blocked: doorZones(plan, room), use }, out = [];
  const keep = (it) => { if (it) out.push(it); return it; };
  const put = (kind, w, d, options, extra) => keep(item(kind, place(ctx, w, d, options), w, d, extra));
  const area = room.w * room.h, small = Math.min(room.w, room.h);
  const corner = { positions: ["start", "end", "centre"] };
  switch (room.type) {
    case "bedroom":
      (small >= 2.9 && area >= 10.5 && (put("bed", 2.5, 2.0, { avoidWindow: true, clearance: 0.7, positions: ["centre"] }, 0.45)
        || put("bed", 1.6, 2.0, { avoidWindow: true, clearance: 0.7 })))
        || put("bed", 0.9, 1.95, { avoidWindow: true, clearance: 0.7, positions: ["start", "end", "centre"] });
      if (area >= 9) put("wardrobe", area >= 12 ? 1.5 : 1.1, 0.58, { ...corner, avoidWindow: true });
      if (area >= 14) put("desk", 1.1, 1.1, corner);
      break;
    case "living": case "living_room": case "salon": {
      const wide = small >= 3.4 ? 2.3 : 1.8;
      const sofa = put("sofa", wide, 0.9, { avoidWindow: true, clearance: 1.6 }) || put("sofa", 1.8, 0.9, { clearance: 0.8 });
      if (sofa) {
        // Table basse devant le canapé, meuble télé en face sur le mur opposé.
        const length = sofa.side === "N" || sofa.side === "S" ? sofa.w : sofa.h;
        const mid = sofa.start + length / 2, opposite = { N: "S", S: "N", W: "E", E: "W" }[sofa.side];
        keep(item("table", placeAt(ctx, sofa.side, mid - 0.5, 1.0, 0.55, 0.04 + 0.9 + 0.4), 1.0, 0.55));
        keep(item("tv", placeAt(ctx, opposite, mid - 0.8, 1.6, 0.4, 0.04), 1.6, 0.4));
      }
      if (area >= 20) put("dining", area >= 28 ? 2.5 : 2.1, 1.75, { clearance: 0.9, positions: ["start", "end", "centre"] }, area >= 28 ? 3 : 2);
      if (area >= 16) put("plant", 0.5, 0.5, { positions: ["start", "end"], clearance: 0 });
      break;
    }
    case "dining": put("dining", 2.1, 1.75, { clearance: 0.6 }, 2); break;
    case "kitchen": {
      const length = Math.min(3.6, Math.max(room.w, room.h) - 0.1);
      put("counter", length, 0.6, { longest: true, positions: ["start", "end", "centre"] })
        || put("counter", Math.min(2.4, Math.min(room.w, room.h) - 0.1), 0.6, corner) || put("counter", 1.5, 0.6, corner);
      if (area >= 11) put("dining", 1.7, 1.65, { clearance: 0.8 }, 1) || put("dining", 1.5, 1.5, { clearance: 0.8 }, 1);
      break;
    }
    case "bathroom":
      (area >= 4.5 && put("bath", 1.7, 0.75, corner)) || put("shower", 0.9, 0.9, corner);
      put("basin", 0.65, 0.46, { positions: ["centre", "start", "end"], clearance: 0.5 });
      put("toilet", 0.4, 0.7, { positions: ["start", "end", "centre"], clearance: 0.5 });
      break;
    case "wc": case "toilet":
      put("toilet", 0.4, 0.7, { clearance: 0.4 });
      put("basin", 0.42, 0.32, { ...corner, clearance: 0.3 });
      break;
    case "office": case "study":
      put("desk", 1.4, 1.1, { clearance: 0.6 });
      put("wardrobe", 1.2, 0.4, corner);
      break;
    default:
  }
  return out;
}

// Forme locale → repère du plan, selon le mur d'appui du meuble.
export function toPlan(it, s) {
  const map = (u, v) => it.side === "S" ? [it.x + u, it.y + v] : it.side === "N" ? [it.x + u, it.y + it.h - v]
    : it.side === "W" ? [it.x + v, it.y + u] : [it.x + it.w - v, it.y + u];
  const flip = it.side === "W" || it.side === "E";
  if (s.shape === "rect") {
    const [p, q] = [map(s.u, s.v), map(s.u + s.w, s.v + s.d)];
    return { shape: "rect", x: Math.min(p[0], q[0]), y: Math.min(p[1], q[1]), w: Math.abs(q[0] - p[0]), h: Math.abs(q[1] - p[1]), r: s.r };
  }
  if (s.shape === "line") { const [p, q] = [map(s.u, s.v), map(s.u2, s.v2)]; return { shape: "line", x1: p[0], y1: p[1], x2: q[0], y2: q[1] }; }
  const [cx, cy] = map(s.u, s.v);
  return s.shape === "circle" ? { shape: "circle", cx, cy, r: s.r } : { shape: "ellipse", cx, cy, rx: flip ? s.rv : s.ru, ry: flip ? s.ru : s.rv };
}

// ---------- cotes et étiquettes ----------

// Nu extérieur du bâtiment, d'après les murs (épaisseur comprise).
export function footprint(plan) {
  const list = plan.walls.some((w) => w.exterior) ? plan.walls.filter((w) => w.exterior) : plan.walls;
  if (!list.length) {
    const xs = plan.rooms.flatMap((r) => [r.x, r.x + r.w]), ys = plan.rooms.flatMap((r) => [r.y, r.y + r.h]);
    return { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) };
  }
  const t = (w) => w.thickness / 2;
  return { x0: Math.min(...list.map((w) => Math.min(w.x1, w.x2) - t(w))), y0: Math.min(...list.map((w) => Math.min(w.y1, w.y2) - t(w))),
    x1: Math.max(...list.map((w) => Math.max(w.x1, w.x2) + t(w))), y1: Math.max(...list.map((w) => Math.max(w.y1, w.y2) + t(w))) };
}

// Cotes sur les quatre côtés : chaque côté cote les pièces de la rangée qui le borde (dimensions
// intérieures) ; le sud et l'ouest portent en plus la cote hors tout. `chain: false` ne garde que le hors-tout.
// Chaque cote : axe, côté, de `from` à `to`, ligne à la position `at`, départ des lignes d'attache `base`.
export function dimensions(plan, { chain = true, near = 0.7, far = 1.3 } = {}) {
  const f = footprint(plan), out = [];
  if (chain && plan.rooms.length) {
    const rooms = plan.rooms;
    const south = Math.min(...rooms.map((r) => r.y)), north = Math.max(...rooms.map((r) => r.y + r.h));
    const west = Math.min(...rooms.map((r) => r.x)), east = Math.max(...rooms.map((r) => r.x + r.w));
    const row = (keep, axis, at, base, side) => rooms.filter(keep).sort((p, q) => p[axis] - q[axis]).forEach((r) =>
      out.push({ axis, side, from: r[axis], to: r[axis] + (axis === "x" ? r.w : r.h), at, base, value: axis === "x" ? r.w : r.h, level: "room" }));
    row((r) => r.y <= south + EPS, "x", f.y0 - near, f.y0, "south");
    row((r) => r.y + r.h >= north - EPS, "x", f.y1 + near, f.y1, "north");
    row((r) => r.x <= west + EPS, "y", f.x0 - near, f.x0, "west");
    row((r) => r.x + r.w >= east - EPS, "y", f.x1 + near, f.x1, "east");
  }
  out.push({ axis: "x", side: "south", from: f.x0, to: f.x1, at: f.y0 - far, base: f.y0, value: f.x1 - f.x0, level: "overall" });
  out.push({ axis: "y", side: "west", from: f.y0, to: f.y1, at: f.x0 - far, base: f.x0, value: f.y1 - f.y0, level: "overall" });
  return out;
}

// Emplacement de l'étiquette d'une pièce (bloc w × h) : le plus près du centre, sans toucher les
// zones `avoid` (meubles, débattement des portes). Renvoie le centre du bloc, ou null si rien n'est libre.
export function labelSpot(room, w, h, avoid, margin = 0.1) {
  const spanX = room.w - w - 2 * margin, spanY = room.h - h - 2 * margin;
  if (spanX < 0 || spanY < 0) return null;
  const steps = [0, -1, 1, -2, 2, -3, 3, -4, 4], spots = [];
  for (const i of steps) for (const j of steps)
    spots.push({ x: room.x + room.w / 2 + (i / 8) * spanX, y: room.y + room.h / 2 + (j / 8) * spanY, far: i * i * spanX * spanX + j * j * spanY * spanY });
  spots.sort((p, q) => p.far - q.far);
  const free = spots.find((s) => !avoid.some((a) => hit({ x: s.x - w / 2, y: s.y - h / 2, w, h }, a, 0.05)));
  return free ? { x: free.x, y: free.y } : null;
}

// Échelle graphique : longueur totale et pas, selon la largeur du bâtiment.
export function scaleBar(width) {
  return width >= 9 ? { length: 5, step: 1 } : width >= 4 ? { length: 2, step: 0.5 } : { length: 1, step: 0.25 };
}
