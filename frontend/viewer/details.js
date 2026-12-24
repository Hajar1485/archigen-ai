import * as THREE from "three";
import { boxOnWall, solidBands } from "./geometry.js";
import { boxFactory, palette } from "./materials.js";
import { overlaps } from "./site-geometry.js";

export function buildDetails(plan, cap, mat = palette(plan.design.materials), style) {
  const root = new THREE.Group(),
    parts = {},
    box = boxFactory();
  for (const k of ["exterior", "interior", "furniture"]) {
    parts[k] = new THREE.Group();
    root.add(parts[k]);
  }
  // A shallow base finish follows only outward faces with an identifiable room side.
  for (const w of plan.walls.filter(w=>w.exterior)) {
    const room = plan.floors.find(r=>w.adjacent_room_ids?.includes(r.id));
    if (!room) continue;
    const outward = Math.sign((w.x1-room.position[0])*w.uy + (-w.y1-room.position[2])*w.ux);
    if (!outward) continue;
    for (const band of solidBands(w.start,w.end,Math.min(style?.baseHeight ?? .20,cap),w.openings)) {
      const s = boxOnWall(w,band.a,band.b,band.bottom,band.top,.018);
      const offset = outward*(w.thickness/2+.009);
      s.position[0] += offset*w.uy;
      s.position[2] += offset*w.ux;
      box(parts.exterior,s.position,s.size,mat(null,style ? "limestone" : "concrete",false,style?.baseColor),s.angle).userData={wallId:w.id};
    }
  }
  const obstacles = [];
  for (const w of plan.walls)
    for (const o of w.openings) {
      const isDoor = o.kind === "door",
        a = o.offset,
        b = a + o.width,
        low = o.sill,
        high = low + o.height;
      if (o.kind !== "window") {
        const mid = boxOnWall(w, a, b, 0, 1, 1.5).position;
        obstacles.push({
          x: mid[0] - (Math.abs(w.ux) * o.width + Math.abs(w.uy) * 1.5) / 2,
          y: -mid[2] - (Math.abs(w.uy) * o.width + Math.abs(w.ux) * 1.5) / 2,
          w: Math.abs(w.ux) * o.width + Math.abs(w.uy) * 1.5,
          h: Math.abs(w.uy) * o.width + Math.abs(w.ux) * 1.5
        });
      }
      if (low >= cap) continue;
      const spec = (isDoor ? plan.design.doors : plan.design.windows)?.[o.id] ?? {};
      const trim = spec.frame_width ?? Math.min(0.045, o.width / 5, o.height / 5);
      const depth = Math.min(spec.frame_depth ?? 0.07, w.thickness);
      const group = parts[w.exterior ? "exterior" : "interior"];
      function piece(start, end, lo, hi, d, material, shift = 0) {
        hi = Math.min(cap, hi);
        if (hi <= lo || end <= start) return;
        const s = boxOnWall(w, start, end, lo, hi, d);
        s.position[0] += shift * w.uy;
        s.position[2] += shift * w.ux;
        const m = box(group, s.position, s.size, material, s.angle);
        m.userData = { openingId: o.id, wallId: w.id };
        return m;
      }
      if (o.kind !== "window" && low === 0) {
        piece(a, b, -.016, .002, w.thickness, mat(null,"concrete"));
      }
      if (o.kind === "opening") continue;
      const frame = mat(spec.frame_material, isDoor ? "veneer" : "metal", false, isDoor ? undefined : "#464a49");
      piece(a, a + trim, low, high, depth, frame);
      piece(b - trim, b, low, high, depth, frame);
      piece(a + trim, b - trim, high - trim, high, depth, frame);
      if (isDoor) {
        const thickness = Math.min(spec.leaf_thickness ?? 0.04, w.thickness);
        piece(a + trim, b - trim, low + 0.008, high - trim, thickness, mat(spec.leaf_material, "veneer"));
        if (w.exterior && !spec.leaf_material) {
          for (const side of [-1,1]) for (const fraction of [.25,.5,.75]) {
            const at=low+o.height*fraction;
            piece(a+trim,b-trim,at,at+.006,.002,mat(null,"metal"),side*(thickness/2+.001));
          }
        }
        const latch = spec.hinge === "end" ? a + 2 * trim : b - 2 * trim;
        const length = Math.min(0.1, (o.width - 2 * trim) / 4);
        const h = low + Math.min(0.98, o.height * 0.55);
        for (const side of [-1, 1]) piece(
          Math.max(a + trim, latch - length),
          Math.min(b - trim, latch + length),
          h,
          h + (spec.operation === "sliding" ? 0.1 : 0.025),
          0.018,
          mat(null, "metal", false, "#7c7b70"),
          side * (thickness / 2 + 0.009)
        );
      } else {
        piece(a + trim, b - trim, low, low + trim, w.exterior ? w.thickness + .05 : depth, frame);
        const glass = piece(
          a + trim,
          b - trim,
          low + trim,
          high - trim,
          0.008,
          mat(spec.glazing_material, "glass", true)
        );
        if (glass) glass.castShadow = false;
        for (let i = 1; i < (spec.columns ?? 1); i++) {
          const at = a + (o.width * i) / spec.columns;
          piece(at - trim / 2, at + trim / 2, low + trim, high - trim, depth, frame);
        }
        for (let i = 1; i < (spec.rows ?? 1); i++) {
          const at = low + (o.height * i) / spec.rows;
          piece(a + trim, b - trim, at - trim / 2, at + trim / 2, depth, frame);
        }
      }
    }
  for (const f of plan.design.furniture ?? []) {
    if (f.height > cap || obstacles.some((o) => overlaps(o, f))) continue;
    obstacles.push(f);
    const x = f.x + f.w / 2,
      z = -f.y - f.h / 2,
      h = f.height,
      wood = mat(f.material, "wood");
    const place = (cx, cy, cz, w, height, d, m) =>
      box(parts.furniture, [cx, cy, cz], [w, height, d], m);
    if (f.kind === "table") {
      place(x, h * 0.92, z, f.w, h * 0.16, f.h, wood);
      for (const dx of [-0.38, 0.38])
        for (const dz of [-0.38, 0.38])
          place(x + dx * f.w, h * 0.42, z + dz * f.h, f.w * 0.08, h * 0.84, f.h * 0.08, wood);
    } else if (f.kind === "sofa") {
      const cloth = mat(f.material, "plaster");
      place(x, h * 0.27, z, f.w, h * 0.54, f.h, cloth);
      place(x, h * 0.74, z - f.h * 0.42, f.w, h * 0.52, f.h * 0.16, cloth);
      for (const end of [-1, 1])
        place(x + end * f.w * 0.455, h * 0.59, z, f.w * 0.09, h * 0.36, f.h, cloth);
    } else {
      place(x, h * 0.22, z, f.w, h * 0.44, f.h, wood);
      place(x, h * 0.62, z, f.w * 0.96, h * 0.34, f.h * 0.96, mat(null, "plaster"));
      place(x, h * 0.88, z - f.h * 0.31, f.w * 0.8, h * 0.24, f.h * 0.27, mat(null, "tile"));
    }
  }
  return { root, parts };
}
