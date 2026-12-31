import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import * as G from "../../frontend/editor-ops.js";
const load = () => JSON.parse(fs.readFileSync(new URL("../../data/examples/simple_floorplan.json", import.meta.url)));

test("resize, openings, delete", () => {
  const p = load();
  G.resizeRoom(p, "living", "w", 4.34);
  assert.equal(p.rooms[0].w, 4.34);
  assert.equal(p.rooms[1].w, 3.34);
  assert.equal(p.walls.find((w) => w.id === "partition").x1, 5.5);
  assert.deepEqual(G.problems(p), []);
  G.moveWall(p, "west", -0.5);                       // l'origine des murs sud et nord suit
  assert.equal(p.openings[0].offset, 1.3);
  G.setKind(p.openings[0], "window");
  assert.equal(p.openings[0].sill, 0.9);
  p.openings[0].width = 20;
  assert.ok(G.problems(p).length);
  G.remove(p, "room", "bed");
  assert.ok(!p.walls.some((w) => w.id === "east"));
});
