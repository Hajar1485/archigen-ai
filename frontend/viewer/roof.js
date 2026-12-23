import * as THREE from "three";
import { boxFactory, palette } from "./materials.js";
import { roofBounds } from "./site-geometry.js";

export function buildRoof(plan, surfaceLibrary) {
  const root = new THREE.Group(),
    rect = roofBounds(plan);
  if (!rect)
    return { root, warning: "Toiture indisponible · contour rectangulaire fermé non vérifié." };
  const spec = plan.design.roof ?? {},
    kind = spec.kind ?? "flat",
    alongX = spec.ridge_axis !== "y";
  const along = alongX ? rect.w : rect.h,
    across = alongX ? rect.h : rect.w,
    over = spec.overhang ?? 0.3;
  const span = along + 2 * over,
    t = spec.thickness ?? 0.14;
  const mat = palette(plan.design.materials, surfaceLibrary),
    box = boxFactory();
  root.position.set(rect.x + rect.w / 2, plan.height, -rect.y - rect.h / 2);
  root.rotation.y = alongX ? 0 : Math.PI / 2;
  const angle = kind === "flat" ? 0 : ((spec.pitch_deg ?? 25) * Math.PI) / 180;
  const rise = across * Math.tan(angle) * (kind === "gable" ? 0.5 : 1);
  if (rise > 0) {
    const section = new THREE.Shape();
    section.moveTo(-across / 2, 0);
    section.lineTo(across / 2, 0);
    section.lineTo(kind === "gable" ? 0 : across / 2, rise);
    section.closePath();
    const g = new THREE.ExtrudeGeometry(section, { depth: along, bevelEnabled: false });
    g.rotateY(-Math.PI / 2);
    g.translate(along / 2, 0, 0);
    const infill = new THREE.Mesh(g, mat(null, "plaster"));
    infill.castShadow = true;
    root.add(infill);
  }
  const foot = -across / 2 - over,
    end = -foot;
  const slopes =
    kind === "gable"
      ? [
          [foot, 0, angle],
          [0, end, -angle]
        ]
      : [[foot, end, angle]];
  for (const [start, stop, slope] of slopes) {
    const mid = (start + stop) / 2;
    const y =
      kind === "gable" ? rise - Math.abs(mid) * Math.tan(angle) : (mid + across / 2) * Math.tan(angle);
    const sheet = box(
      root,
      [0, y + (t * Math.cos(slope)) / 2, mid - (t * Math.sin(slope)) / 2],
      [span, t, (stop - start) / Math.cos(slope)],
      mat(spec.material, "slate")
    );
    sheet.rotation.x = -slope;
    // Edge flashing follows each existing rake without changing the roof profile.
    for (const sign of [-1,1]) {
      const flashing = box(root, [sign*(span/2+.009), sheet.position.y, sheet.position.z],
        [.018, t+.018, (stop-start)/Math.cos(slope)], mat(null,"metal"));
      flashing.rotation.x = -slope;
    }
  }
  if (kind === "gable") {
    const ridge = box(root, [0, rise + t, 0], [span, 0.07, 0.16], mat(spec.material, "slate"));
    ridge.castShadow = true;
  }
  for (const edge of kind === "gable" ? [foot, end] : [foot]) {
    const gutterHeight = kind === "flat" ? 0 : -over * Math.tan(angle);
    box(root, [0, gutterHeight, edge], [span, 0.09, 0.11], mat(null, "metal"));
  }
  return { root, warning: "" };
}
