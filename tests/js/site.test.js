import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Box3, SRGBColorSpace, NoColorSpace } from "three";
import { preparePlan } from "../../frontend/viewer/geometry.js";
import { buildDetails } from "../../frontend/viewer/details.js";
import { disposeTree } from "../../frontend/viewer/model.js";
import { roofBounds, siteLayout, overlaps } from "../../frontend/viewer/site-geometry.js";
import { buildRoof } from "../../frontend/viewer/roof.js";
import { buildEnvironment } from "../../frontend/viewer/environment.js";
import { wallMeshGeometry } from "../../frontend/viewer/wall-mesh.js";
import { createSurfaceLibrary, palette } from "../../frontend/viewer/materials.js";

const raw = () =>
  JSON.parse(readFileSync(new URL("../../data/examples/residential_v2.json", import.meta.url)));
test("closed exterior supports three roof profiles independently of site dimensions", () => {
  const plan = preparePlan(raw()),
    rect = roofBounds(plan);
  for (const kind of ["flat", "shed", "gable"])
    for (const axis of ["x", "y"]) {
      plan.design.roof.kind = kind;
      plan.design.roof.ridge_axis = axis;
      const roof = buildRoof(plan),
        b = new Box3().setFromObject(roof.root);
      assert.equal(roof.warning, "");
      assert.ok(b.max.x - b.min.x >= rect.w && b.max.x - b.min.x < rect.w + 1);
      assert.ok(b.max.y > plan.height && b.max.y < plan.height + 9);
      disposeTree(roof.root);
    }
  plan.walls = plan.walls.slice(1);
  assert.equal(roofBounds(plan), null);
  assert.match(buildRoof(plan).warning, /contour/);
});
test("terrain, street, sidewalk and vegetation respect measured and reserved footprints", () => {
  const plan = preparePlan(raw()),
    a = siteLayout(plan);
  assert.deepEqual(a, siteLayout(plan));
  assert.ok(a.plants.length > 2);
  assert.equal(a.road.w, 5.6);
  assert.equal(a.sidewalk.w, 1.5);
  assert.equal(a.streetClear, true);
  assert.ok(!overlaps(a.plot, a.road) && !overlaps(a.road, a.sidewalk));
  assert.equal(a.paths.length, 1);
  assert.equal(a.paths[0].x, a.plot.x);
  assert.ok(Math.abs(a.paths[0].x + a.paths[0].w - a.building.x) < 1e-6);
  const occupied = [a.exclusion, ...a.paths, ...a.objects];
  for (const p of a.plants) {
    const r = { x: p.x - p.radius, y: p.y - p.radius, w: p.radius * 2, h: p.radius * 2 };
    assert.ok(r.x >= a.plot.x && r.x + r.w <= a.plot.x + a.plot.w);
    assert.ok(r.y >= a.plot.y && r.y + r.h <= a.plot.y + a.plot.h);
    assert.ok(!occupied.some((b) => overlaps(b, r)));
    occupied.push(r);
  }
  plan.design.site.access_kind = "driveway";
  const { curbs } = siteLayout(plan);
  assert.equal(curbs.length, 2);
  plan.design.site.seed++;
  assert.notDeepEqual(a.plants, siteLayout(plan).plants);
  const env = buildEnvironment(plan);
  assert.ok(env.root.children.some((mesh) => mesh.isInstancedMesh));
  disposeTree(env.root);
});
test("missing site, rooms only and conflicting placement have safe fallbacks", () => {
  const plan = preparePlan({ rooms: [{ id: "r", x: -30, y: 62, w: 3, h: 4 }] });
  const a = siteLayout(plan);
  assert.ok(a.plot.x < -30 && a.plot.y < 62);
  assert.equal(a.paths.length, 0);
  assert.equal(roofBounds(plan), null);
  const rich = preparePlan(raw());
  rich.design.site.plants.push({ kind: "tree", x: 10, y: 6, radius: 1, height: 4 });
  assert.ok(!siteLayout(rich).plants.some((p) => p.x === 10 && p.y === 6));
});
test("window divisions, door leaves, UVs and cut height remain in the real openings", () => {
  const plan = preparePlan(raw()),
    window = plan.walls.flatMap((w) => w.openings).find((o) => o.kind === "window");
  const wall = plan.walls.find((w) => w.openings.includes(window));
  const parts = buildDetails(plan, plan.height);
  const meshes = parts.parts.exterior.children.filter((m) => m.userData.openingId === window.id);
  assert.equal(meshes.length, 3); // batched frame, sill and pane
  for (const mesh of meshes) {
    const b = new Box3().setFromObject(mesh);
    assert.ok(b.min.y >= window.sill - 1e-6 && b.max.y <= window.sill + window.height + 1e-6);
    const s = (mesh.position.x - wall.x1) * wall.ux + (-mesh.position.z - wall.y1) * wall.uy;
    assert.ok(s >= window.offset && s <= window.offset + window.width);
  }
  let entranceParts=0;
  parts.parts.exterior.traverse(m=>{if(m.isMesh && m.userData.openingId==="entrance") entranceParts++;});
  assert.ok(entranceParts>=4);
  const cut = buildDetails(plan, 0.85);
  assert.ok(new Box3().setFromObject(cut.parts.exterior).max.y <= 0.850001);
  const geometry = wallMeshGeometry([{ a: 0, b: 3, bottom: 0, top: 2 }], 0.2);
  assert.equal(geometry.attributes.position.count, geometry.attributes.uv.count);
  assert.deepEqual([...geometry.attributes.uv.array].slice(0, 6), [0, 0, 3, 0, 3, 2]);
  geometry.dispose();
  disposeTree(parts.root);
  disposeTree(cut.root);
});

test("inside wall finish assigns only inward triangles without changing the wall surface", () => {
  const bands = [{a:0,b:3,bottom:0,top:2.7}];
  const plain = wallMeshGeometry(bands,.2);
  for(const inward of [-1,1]) {
    const sided = wallMeshGeometry(bands,.2,inward);
    assert.deepEqual(sided.attributes.position.array,plain.attributes.position.array);
    assert.equal(sided.index.count,plain.attributes.position.count);
    const group = sided.groups.find(g=>g.materialIndex===1);
    assert.equal(group.count,6);
    for(let i=group.start;i<group.start+group.count;i++) {
      assert.equal(sided.attributes.normal.getZ(sided.index.getX(i)),inward);
    }
    sided.dispose();
  }
  plain.dispose();
});

test("surface library shares map data and preserves metric catalog repeats", () => {
  const library = createSurfaceLibrary();
  const plaster = palette({},library)(null,"plaster");
  const custom = palette({lime:{kind:"plaster",repeat_m:1.45}},library)("lime","plaster");
  assert.equal(plaster.map.source,custom.map.source);
  assert.equal(plaster.map.colorSpace,SRGBColorSpace);
  assert.equal(plaster.normalMap.colorSpace,NoColorSpace);
  assert.equal(plaster.roughnessMap.colorSpace,NoColorSpace);
  assert.equal(custom.map.repeat.x,1/1.45);
  assert.equal(plaster.map.repeat.x,1/.8);
  for(const map of [custom.map,custom.normalMap,custom.roughnessMap]) map.dispose();
  custom.dispose();
  plaster.dispose();
  library.dispose();
});
