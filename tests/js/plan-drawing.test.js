import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dimensions, doorPath, doorSymbols, doorZones, footprint, furnish, labelSpot, scaleBar, swingBox, toPlan } from "../../frontend/plan-drawing.js";

const load = (name) => JSON.parse(readFileSync(new URL(`../../data/examples/${name}.json`, import.meta.url)));
const PLANS = ["residential_v2", "simple_floorplan", "residential_floorplan"].map(load);
const overlap = (p, q) => p.x < q.x + q.w - 1e-9 && q.x < p.x + p.w - 1e-9 && p.y < q.y + q.h - 1e-9 && q.y < p.y + p.h - 1e-9;

// Deux pièces de part et d'autre d'une cloison verticale, un couloir au sud.
const plan = {
  rooms: [
    { id: "hall", name: "Couloir", type: "corridor", x: 0, y: 0, w: 8, h: 1.4 },
    { id: "bed", name: "Chambre", type: "bedroom", x: 0, y: 1.5, w: 4, h: 3.5 },
    { id: "bath", name: "Salle de bain", type: "bathroom", x: 4.1, y: 1.5, w: 1.8, h: 3.5 },
    { id: "living", name: "Séjour", type: "living", x: 6, y: 1.5, w: 2, h: 3.5 },
  ],
  walls: [
    { id: "south", x1: -0.1, y1: -0.1, x2: 8.1, y2: -0.1, thickness: 0.2, exterior: true },
    { id: "north", x1: -0.1, y1: 5.1, x2: 8.1, y2: 5.1, thickness: 0.2, exterior: true },
    { id: "west", x1: -0.1, y1: -0.1, x2: -0.1, y2: 5.1, thickness: 0.2, exterior: true },
    { id: "east", x1: 8.1, y1: -0.1, x2: 8.1, y2: 5.1, thickness: 0.2, exterior: true },
    { id: "hall-north", x1: -0.1, y1: 1.45, x2: 8.1, y2: 1.45, thickness: 0.1, exterior: false },
  ],
  openings: [
    { id: "door-bed", kind: "door", wall_id: "hall-north", offset: 0.4, width: 0.9, connected_room_ids: ["hall", "bed"] },
    { id: "door-bath", kind: "door", wall_id: "hall-north", offset: 4.6, width: 0.8, connected_room_ids: ["bath", "hall"] },
    { id: "entrance", kind: "door", wall_id: "west", offset: 0.3, width: 0.9, connected_room_ids: ["hall"] },
    { id: "win", kind: "window", wall_id: "north", offset: 1, width: 1.2, connected_room_ids: ["bed"] },
  ],
};

test("a door swings into the served room, never into the corridor, with a quarter-circle arc", () => {
  const doors = Object.fromEntries(doorSymbols(plan).map((d) => [d.id, d]));
  assert.deepEqual(Object.keys(doors).sort(), ["door-bath", "door-bed", "entrance"]);
  assert.equal(doors["door-bed"].room, "bed");
  assert.equal(doors["door-bath"].room, "bath");
  assert.equal(doors.entrance.room, "hall");
  const bed = doors["door-bed"];
  assert.ok(bed.leaf[1] > 1.5 && Math.abs(bed.leaf[1] - bed.hinge[1] - 0.9) < 1e-9);    // vantail vers le nord, dans la chambre
  assert.ok(Math.abs(bed.hinge[0] - 0.3) < 1e-9, "charnière côté mur ouest de la chambre");
  assert.ok(Math.abs(Math.hypot(bed.closed[0] - bed.hinge[0], bed.closed[1] - bed.hinge[1]) - bed.radius) < 1e-9);
  const path = doorPath(bed);
  assert.match(path.arc, /^M [\d.-]+ [\d.-]+ A 0\.9 0\.9 0 0 [01] [\d.-]+ [\d.-]+$/);
  assert.ok(doors.entrance.leaf[0] > 0, "la porte d'entrée s'ouvre vers l'intérieur");
});

test("furniture stays inside its room, clear of doors and of other furniture", () => {
  for (const p of [plan, ...PLANS]) for (const room of p.rooms) {
    const items = furnish(p, room), zones = doorZones(p, room);
    for (const [i, it] of items.entries()) {
      assert.ok(it.x >= room.x && it.y >= room.y && it.x + it.w <= room.x + room.w + 1e-9 && it.y + it.h <= room.y + room.h + 1e-9,
        `${room.id}: ${it.kind} hors de la pièce`);
      assert.ok(!zones.some((z) => overlap(it, z)), `${room.id}: ${it.kind} devant une porte`);
      assert.ok(!items.slice(i + 1).some((other) => overlap(it, other)), `${room.id}: meubles superposés`);
      for (const shape of it.shapes) {
        const g = toPlan(it, shape);
        const box = g.shape === "rect" ? g : g.shape === "line" ? { x: Math.min(g.x1, g.x2), y: Math.min(g.y1, g.y2), w: Math.abs(g.x2 - g.x1), h: Math.abs(g.y2 - g.y1) }
          : { x: g.cx - (g.rx ?? g.r), y: g.cy - (g.ry ?? g.r), w: 2 * (g.rx ?? g.r), h: 2 * (g.ry ?? g.r) };
        assert.ok(box.x >= it.x - 1e-9 && box.y >= it.y - 1e-9 && box.x + box.w <= it.x + it.w + 1e-9 && box.y + box.h <= it.y + it.h + 1e-9,
          `${room.id}: forme de ${it.kind} hors de son emprise`);
      }
    }
  }
  const kinds = (id, source = plan) => furnish(source, source.rooms.find((r) => r.id === id)).map((it) => it.kind);
  assert.deepEqual(kinds("bed"), ["bed", "wardrobe", "desk"]);        // 14 m² : lit double, penderie, bureau
  assert.deepEqual(kinds("bath"), ["bath", "basin", "toilet"]);
  assert.deepEqual(kinds("hall"), []);
  assert.deepEqual(kinds("living"), ["sofa", "table", "tv"]);         // 2 m de large : canapé, table basse, télé en face
  // Séjour et cuisine de l'exemple de référence : salon complet, plan de travail équipé.
  const reference = PLANS[0], living = reference.rooms.find((r) => r.type === "living"), kitchen = reference.rooms.find((r) => r.type === "kitchen");
  assert.ok(["sofa", "table", "dining"].every((k) => kinds(living.id, reference).includes(k)), kinds(living.id, reference).join());
  assert.equal(kinds(kitchen.id, reference)[0], "counter");
});

test("the bed head avoids the window wall when another wall is free", () => {
  const room = { id: "r", type: "bedroom", x: 0, y: 0, w: 4.2, h: 4.2 };
  const walls = [{ id: "n", x1: 0, y1: 4.3, x2: 4.2, y2: 4.3, thickness: 0.2, exterior: true }, { id: "s", x1: 0, y1: -0.06, x2: 4.2, y2: -0.06, thickness: 0.12 }];
  const openings = [{ id: "w", kind: "window", wall_id: "n", offset: 1.5, width: 1.2, connected_room_ids: ["r"] },
    { id: "d", kind: "door", wall_id: "s", offset: 3.2, width: 0.9, connected_room_ids: ["r"] }];
  const bed = furnish({ rooms: [room], walls, openings }, room)[0];
  assert.equal(bed.kind, "bed");
  assert.ok(["W", "E"].includes(bed.side), `tête de lit sur ${bed.side}`);
});

test("dimension chains run along the four sides, with the overall size on the south and west", () => {
  const f = footprint(plan);
  assert.deepEqual(Object.values(f).map((v) => Math.round(v * 100) / 100), [-0.2, -0.2, 8.2, 5.2]);
  const all = dimensions(plan);
  const pick = (side, level = "room") => all.filter((c) => c.side === side && c.level === level);
  assert.deepEqual(pick("south").map((c) => c.value), [8]);                 // le couloir, seule pièce au sud
  assert.deepEqual(pick("north").map((c) => c.value), [4, 1.8, 2]);         // chambre, salle de bain, séjour
  assert.deepEqual(pick("west").map((c) => c.value), [1.4, 3.5]);           // couloir puis chambre
  assert.deepEqual(pick("east").map((c) => c.value), [1.4, 3.5]);
  assert.ok(Math.abs(pick("south", "overall")[0].value - 8.4) < 1e-9);
  assert.ok(Math.abs(pick("west", "overall")[0].value - 5.4) < 1e-9);
  assert.ok(pick("south", "overall")[0].at < pick("south")[0].at, "le hors-tout est la ligne la plus éloignée");
  assert.ok(pick("north")[0].at > f.y1 && pick("east")[0].at > f.x1);
  assert.equal(dimensions(plan, { chain: false }).length, 2);
});

test("a room label avoids furniture and door swings when there is room for it", () => {
  const room = { x: 0, y: 0, w: 4, h: 3 };
  assert.deepEqual(labelSpot(room, 1.5, 0.8, []), { x: 2, y: 1.5 });
  const bed = { x: 1, y: 0.9, w: 2, h: 2.1 };                               // occupe le centre et le nord
  const spot = labelSpot(room, 1.5, 0.6, [bed]);
  assert.ok(spot && spot.y + 0.3 <= bed.y, "étiquette au sud du lit");
  assert.ok(spot.x - 0.75 >= 0.1 && spot.x + 0.75 <= 3.9);
  assert.equal(labelSpot(room, 1.5, 0.6, [{ x: 0, y: 0, w: 4, h: 3 }]), null);
  assert.equal(labelSpot(room, 4.5, 0.6, []), null);
});

test("door swing box and scale bar", () => {
  const bed = doorSymbols(plan).find((d) => d.id === "door-bed"), box = swingBox(bed);
  assert.ok(Math.abs(box.w - 0.9) < 1e-9 && Math.abs(box.h - 0.9) < 1e-9 && box.y >= 1.5 - 1e-9, "carré de 0,90 m dans la chambre");
  assert.equal(doorSymbols(plan).find((d) => d.id === "entrance").exterior, true);
  assert.equal(bed.exterior, false);
  assert.deepEqual(scaleBar(11), { length: 5, step: 1 });
  assert.deepEqual(scaleBar(6), { length: 2, step: 0.5 });
});
