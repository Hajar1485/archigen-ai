// Rectangles: coin inférieur gauche et dimensions en mètres dans le plan.
export function overlaps(a, b) {
  return (
    a.x < b.x + b.w - 1e-6 && a.x + a.w > b.x + 1e-6 && a.y < b.y + b.h - 1e-6 && a.y + a.h > b.y + 1e-6
  );
}
function contains(a, b) {
  return (
    b.x >= a.x - 1e-6 &&
    b.y >= a.y - 1e-6 &&
    b.x + b.w <= a.x + a.w + 1e-6 &&
    b.y + b.h <= a.y + a.h + 1e-6
  );
}
function expand(r, margin) {
  return { x: r.x - margin, y: r.y - margin, w: r.w + 2 * margin, h: r.h + 2 * margin };
}
function extent(rects) {
  const x = Math.min(...rects.map((r) => r.x)),
    y = Math.min(...rects.map((r) => r.y));
  return {
    x,
    y,
    w: Math.max(...rects.map((r) => r.x + r.w)) - x,
    h: Math.max(...rects.map((r) => r.y + r.h)) - y
  };
}
export function houseBounds(plan) {
  const rects = plan.floors.map(({ position: [x, , z], size: [w, , h] }) => ({
    x: x - w / 2,
    y: -z - h / 2,
    w,
    h
  }));
  for (const wall of plan.walls) {
    rects.push(
      expand(
        {
          x: Math.min(wall.x1, wall.x2),
          y: Math.min(wall.y1, wall.y2),
          w: Math.abs(wall.x2 - wall.x1),
          h: Math.abs(wall.y2 - wall.y1)
        },
        wall.thickness / 2
      )
    );
  }
  return extent(rects);
}

// Profil volontairement limité à quatre côtés complets. Vérifie aussi les pièces.
export function roofBounds(plan) {
  const walls = plan.walls.filter((w) => w.exterior);
  if (walls.length !== 4) return null;
  const axes = extent(
    walls.flatMap((w) =>
      [
        [w.x1, w.y1],
        [w.x2, w.y2]
      ].map(([x, y]) => ({ x, y, w: 0, h: 0 }))
    )
  );
  const near = (a, b) => Math.abs(a - b) < 1e-6;
  const face = (horizontal, at) => {
    const fixed = horizontal ? "y" : "x",
      along = horizontal ? "x" : "y";
    const min = axes[along],
      max = min + (horizontal ? axes.w : axes.h);
    return walls.find(
      (w) =>
        near(w[fixed + "1"], at) &&
        near(w[fixed + "2"], at) &&
        near(Math.min(w[along + "1"], w[along + "2"]), min) &&
        near(Math.max(w[along + "1"], w[along + "2"]), max)
    );
  };
  const sides = [
    face(false, axes.x),
    face(false, axes.x + axes.w),
    face(true, axes.y),
    face(true, axes.y + axes.h)
  ];
  if (sides.some((w) => !w) || new Set(sides).size !== 4) return null;
  if (
    plan.floors.some(
      ({ position: [x, , z], size: [w, , h] }) => !contains(axes, { x: x - w / 2, y: -z - h / 2, w, h })
    )
  )
    return null;
  const [west, east, south, north] = sides.map((w) => w.thickness / 2);
  return { x: axes.x - west, y: axes.y - south, w: axes.w + west + east, h: axes.h + south + north };
}
export function randomSequence(seed) {
  return () => {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}
export function siteLayout(plan) {
  const design = plan.design.site ?? {},
    building = houseBounds(plan);
  const envelope = plan.site && { x: 0, y: 0, w: plan.site.width, h: plan.site.depth };
  const marginSize = Math.max(3.5, Math.min(8, .26*Math.max(building.w,building.h)));
  const useEnvelope = envelope && contains(envelope, building);
  const plot = design.boundary ?? (useEnvelope ? envelope : expand(building, marginSize));
  const margin = plan.design.roof?.overhang ?? 0.3;
  const exclusion = expand(building, margin + 0.15);
  const paths = [],
    reservations = [];
  let edge = design.access_edge;
  for (const wall of plan.walls.filter((w) => w.exterior)) {
    for (const o of wall.openings.filter((o) => o.kind === "door" || o.kind === "opening")) {
      const s = o.offset + o.width / 2,
        x = wall.x1 + s * wall.ux,
        y = wall.y1 + s * wall.uy;
      const width = Math.max(o.width, design.path_width ?? 1.2);
      let side, path;
      if (Math.abs(wall.ux) < 1e-6) {
        side = x < building.x + building.w / 2 ? "west" : "east";
        const face = x + ((side === "west" ? -1 : 1) * wall.thickness) / 2;
        const end = side === "west" ? plot.x : plot.x + plot.w;
        path = { x: Math.min(face, end), y: y - width / 2, w: Math.abs(end - face), h: width };
      } else if (Math.abs(wall.uy) < 1e-6) {
        side = y < building.y + building.h / 2 ? "south" : "north";
        const face = y + ((side === "south" ? -1 : 1) * wall.thickness) / 2;
        const end = side === "south" ? plot.y : plot.y + plot.h;
        path = { x: x - width / 2, y: Math.min(face, end), w: width, h: Math.abs(end - face) };
      } else continue;
      if (contains(plot, path) && !overlaps(building, path) && path.w * path.h > 0) {
        edge ??= side;
        reservations.push(path);
        if (side === edge) paths.push(path);
      }
    }
  }
  edge ??= "south";
  const vertical = edge === "west" || edge === "east",
    low = edge === "west" || edge === "south";
  const boundary = vertical ? (low ? plot.x : plot.x + plot.w) : low ? plot.y : plot.y + plot.h;
  function strip(offset, width) {
    const start = low ? boundary - offset - width : boundary + offset;
    return vertical
      ? { x: start, y: plot.y, w: width, h: plot.h }
      : { x: plot.x, y: start, w: plot.w, h: width };
  }
  const sw = design.sidewalk_width ?? 1.4,
    rw = design.street_width ?? 5.5;
  const sidewalk = strip(0, sw),
    curb = strip(sw, 0.16),
    road = strip(sw + 0.16, rw);
  let curbs = [curb];
  if (design.access_kind === "driveway") {
    const axis = vertical ? "y" : "x",
      size = vertical ? "h" : "w";
    for (const p of paths) {
      curbs = curbs.flatMap((c) => {
        const a = c[axis],
          b = a + c[size],
          lo = p[axis],
          hi = lo + p[size];
        if (hi <= a || lo >= b) return [c];
        return [
          { ...c, [size]: lo - a },
          { ...c, [axis]: hi, [size]: b - hi }
        ].filter((r) => r[size] > 0);
      });
    }
  }
  // Where no bed was specified, try two modest border beds away from the door.
  const border = Math.min(1.6, plot.w*.15, plot.h*.15);
  const suggestions = [
    {x:plot.x+.35, y:plot.y+plot.h-border-.35, w:plot.w*.45, h:border},
    {x:plot.x+plot.w-border-.35, y:plot.y+.35, w:border, h:plot.h*.4}
  ];
  const gardens = (design.gardens ?? suggestions).filter(
    (r) => contains(plot, r) && ![exclusion, ...reservations].some((b) => overlaps(b, r))
  );
  const plants = [],
    objects = [];
  const blocked = [exclusion, ...reservations, road, sidewalk, curb];
  const accept = (r) => contains(plot, r) && !blocked.some((b) => overlaps(b, r));
  for (const obj of design.objects ?? []) {
    if (accept(obj)) {
      objects.push(obj);
      blocked.push(obj);
    }
  }
  function plant(p, zone) {
    const r = { x: p.x - p.radius, y: p.y - p.radius, w: 2 * p.radius, h: 2 * p.radius };
    if (!contains(zone, r) || !accept(r)) return;
    plants.push(p);
    blocked.push(expand(r, 0.12));
  }
  for (const p of design.plants ?? []) plant(p, plot);
  const rand = randomSequence(design.seed ?? 73);
  for (let i = 0; i < 200 && plants.length < Math.min(20, Math.ceil((plot.w * plot.h) / 24)); i++) {
    const zone = gardens.length && (design.gardens || i%3===0) ? gardens[i % gardens.length] : plot;
    const kind = i % 3 === 0 ? "shrub" : i % 3 === 1 ? "conifer" : "tree";
    const radius = (kind === "shrub" ? 0.28 : 0.65) + rand() * 0.55;
    plant(
      {
        kind,
        radius,
        height: radius * (kind === "shrub" ? 1.5 : 3.9),
        x: zone.x + rand() * zone.w,
        y: zone.y + rand() * zone.h,
        provenance: "illustrative"
      },
      zone
    );
  }
  const streetClear = ![road, sidewalk, curb].some((r) => overlaps(r, building));
  return {
    plot,
    illustrativeExtent: !design.boundary && !useEnvelope,
    building,
    exclusion,
    paths,
    reservations,
    road,
    sidewalk,
    curb,
    curbs,
    edge,
    vertical,
    streetClear,
    gardens,
    plants,
    objects,
    elevation: design.elevation ?? -0.012
  };
}
