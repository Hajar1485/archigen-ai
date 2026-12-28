import test from "node:test";
import assert from "node:assert/strict";
import { assumptions, calibrationState, clampView, detectionTitle, gapLabel, methodInfo, outline, pixelGap,
  splitDiagnostics, zoomAt } from "../../frontend/import-ui.js";

test("pixel gap and calibration states block short or invalid references", () => {
  assert.equal(pixelGap([[0, 0]]), null);
  assert.equal(pixelGap([[0, 0], [3, 4]]), 5);
  const state = (points, value) => calibrationState(points, value);
  assert.deepEqual([state([], "").code, state([], "").blocked], ["empty", false]);
  assert.equal(state([], "3").code, "no-points");
  assert.equal(state([[1, 1]], "3").code, "one-point");
  const short = state([[0, 0], [3, 3.9]], "3");
  assert.ok(short.shortGap && short.blocked && !short.ready, "moins de 5 px");
  assert.equal(state([[0, 0], [3, 4]], "").code, "no-distance");       // 5 px exactement : accepté
  for (const bad of ["0", "-2", "abc", "?"]) {
    const s = state([[0, 0], [100, 0]], bad);
    assert.ok(s.invalidDistance && s.blocked && s.code === "bad-distance", bad);
  }
  const ready = state([[0, 0], [400, 0]], "8");
  assert.ok(ready.ready && !ready.blocked);
  assert.equal(ready.metresPerPixel, 0.02);
  assert.equal(state([[0, 0], [400, 0]], "3,5").metres, 3.5);
  assert.equal(gapLabel(null), "—");
  assert.match(gapLabel(507.22), /^507,2 px$/);
});

test("zoom keeps the pointed pixel in place and never shows outside the image", () => {
  const size = { width: 800, height: 600 }, start = { k: 1, x: 0, y: 0 };
  const zoomed = zoomAt(start, 2, { x: 200, y: 150 }, size);
  assert.deepEqual(zoomed, { k: 2, x: -200, y: -150 });
  // Le point d'image sous le curseur est inchangé : (at - x) / k.
  assert.equal((200 - zoomed.x) / zoomed.k, 200);
  assert.deepEqual(zoomAt(zoomed, 0.01, { x: 0, y: 0 }, size), start, "retour à la vue entière");
  assert.equal(zoomAt(start, 1000, { x: 0, y: 0 }, size).k, 12);
  assert.deepEqual(clampView({ k: 2, x: 500, y: -5000 }, size), { k: 2, x: 0, y: -600 });
});

test("executed method is named and a conventional score is never shown as reliability", () => {
  const opencv = { model_revision: "opencv-bands-v1", checkpoint_sha256: null, inference_seconds: 1, postprocess_seconds: 0.5 };
  const cnn = { model_revision: "cubicasa5k", checkpoint_sha256: "a".repeat(64), selected_resolution: 512 };
  assert.equal(methodInfo(null), null);
  assert.equal(methodInfo(opencv).kind, "opencv");
  assert.match(methodInfo(opencv).confidence, /pas de score/);
  assert.match(methodInfo(opencv).detail, /1,5 s/);
  assert.equal(methodInfo({ ...opencv, model_revision: "trace" }).kind, "trace");
  assert.match(methodInfo(cnn, "auto").title, /repli/);
  assert.doesNotMatch(methodInfo(cnn, "cnn").title, /repli/);
  const wall = { kind: "wall", label: "Wall", score: 1 };
  assert.equal(detectionTitle(wall, "Mur", opencv), "Mur · tracé mesuré");
  assert.equal(detectionTitle(wall, "Mur", cnn), "Mur · Wall");
  assert.equal(detectionTitle({ ...wall, score: 0.873 }, "Mur", cnn), "Mur · Wall · score du modèle 0,87");
  assert.equal(detectionTitle({ ...wall, edited: true }, "Mur", cnn), "Mur · correction manuelle");
  for (const text of [detectionTitle(wall, "Mur", opencv), detectionTitle(wall, "Mur", cnn), methodInfo(opencv).confidence])
    assert.doesNotMatch(text, /%/);
});

test("diagnostics are split into blocking errors and warnings, duplicates counted", () => {
  const result = splitDiagnostics([{ code: "a", message: "Contour ouvert", severity: "error" }, { code: "a", message: "Contour ouvert" },
    { code: "b", message: "Accès à vérifier", severity: "warning" }]);
  assert.deepEqual(result, { errors: [{ message: "Contour ouvert", count: 2 }], warnings: [{ message: "Accès à vérifier", count: 1 }] });
  assert.deepEqual(splitDiagnostics(), { errors: [], warnings: [] });
});

test("grouped rectangles are outlined without a seam", () => {
  const length = (segments) => segments.reduce((sum, [x1, y1, x2, y2]) => sum + Math.abs(x2 - x1) + Math.abs(y2 - y1), 0);
  assert.equal(length(outline([[0, 0, 10, 10]])), 40);
  // Deux rectangles accolés (espace en L) : le bord commun de 6 n'est tracé d'aucun côté.
  const joined = outline([[0, 0, 10, 10], [10, 0, 16, 6]]);
  assert.equal(length(joined), 40 + 24 - 2 * 6);
  assert.ok(!joined.some(([x1, y1, x2, y2]) => x1 === 10 && x2 === 10 && y1 < 6 && y2 <= 6 && y1 === 0), "pas de couture");
  // Séparés par un mur (écart de 8 px) : chacun garde son contour complet.
  assert.equal(length(outline([[0, 0, 10, 10], [18, 0, 24, 6]])), 64);
});

test("3D assumptions list default heights and the assumed north", () => {
  const plan = { wall_height: 2.7, north_angle_deg: 0, orientation_status: "assumed",
    openings: [{ kind: "door", height: 2.1, sill: 0 }, { kind: "window", height: 1.2, sill: 0.9 }, { kind: "window", height: 1.2, sill: 0.9 }] };
  const list = assumptions(plan);
  assert.deepEqual(list.map((item) => item.label), ["Hauteur des murs", "Hauteur des portes", "Fenêtres", "Nord"]);
  assert.equal(list[0].value, "2,70 m");
  assert.match(list[2].value, /1,20 m de haut, allège à 0,90 m/);
  assert.match(list[3].value, /supposé en haut/);
  assert.match(assumptions({ ...plan, orientation_status: "known", north_angle_deg: 30, openings: [] }).at(-1).note, /renseignée/);
  assert.deepEqual(assumptions(null), []);
});
