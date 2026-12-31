// Genuine model smoke test. Start the API with a configured CV worker first.
import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { chromium } from "playwright-core";

const [image, ...values] = process.argv.slice(2);
const [x1, y1, x2, y2, metres] = values.map(Number);
if (!image || (values.length && (values.length !== 5 || !values.every(v => Number.isFinite(Number(v))) || metres <= 0)))
  throw new Error("Usage: node tests/browser/import.mjs image.png [x1 y1 x2 y2 metres]");
const baseURL = process.env.ARCHIGEN_URL ?? "http://127.0.0.1:8000";
const economic = process.env.ARCHIGEN_TEST_ECONOMIC === "1";
const output = process.env.ARCHIGEN_IMPORT_ARTIFACT_DIR ?? ".local-review/screenshots";
await mkdir(output, {recursive: true});
const browser = await chromium.launch({headless: true,
  channel: process.env.BROWSER_CHANNEL ?? "msedge",
  executablePath: process.env.BROWSER_EXECUTABLE,
  args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]});
async function checkImport() {
  const page = await browser.newPage({baseURL, viewport: {width: 1360, height: 1000}});
  const errorLogs = [];
  page.on("pageerror", error => errorLogs.push(error.message));
  await page.goto("/?exemple=simple");
  await page.waitForSelector('#view3d[data-state="ready"]');
  if (economic) {
    await page.selectOption("#reg-profile", "MA_HABITAT_ECONOMIQUE");
    await page.fill("#reg-designation", "Désignation de zone simulée pour le test");
    await page.fill("#reg-coast", "40");
    await page.fill("#reg-coast-source", "Distance du scénario de test");
  }
  const original = await page.locator("#plan-json").inputValue();
  await page.click('[data-source="image"]');
  await page.locator("#img-file").setInputFiles(image);
  await page.locator("#img-stage").waitFor({state: "visible"});
  const stage = page.locator("#img-stage");
  const overlay = page.locator("#img-overlay");
  await stage.screenshot({path: output + "/cv-01-input.png"});

  const waitImport = async () => {
    const result = page.waitForResponse(res => res.url().endsWith("/api/plan/import"), {timeout: 130000});
    await page.click("#btn-import");
    const response = await result;
    assert.equal(response.status(), 200, await response.text());
    return response.json();
  };
  const preview = await waitImport();
  assert.equal(preview.status, "calibration_required");
  assert.ok(preview.analysis.detections.some(d => d.kind === "wall"));
  if (preview.analysis.model_revision === "opencv-bands-v1") {
    assert.equal(preview.analysis.checkpoint_sha256, null);
    assert.ok(await page.isChecked("#img-fit"));
  } else {
    assert.match(preview.analysis.checkpoint_sha256, /^[a-f0-9]{64}$/);
    if (process.env.ARCHIGEN_CV_SHA256)
      assert.equal(preview.analysis.checkpoint_sha256, process.env.ARCHIGEN_CV_SHA256);
  }
  await page.waitForSelector("#img-overlay .detection");
  assert.equal(await page.locator("#plan-json").inputValue(), original);
  await stage.screenshot({path: output + "/cv-02-detections.png"});
  await page.check("#img-fit");
  assert.ok(await overlay.locator("rect").count());
  await page.uncheck("#img-detections");
  await stage.screenshot({path: output + "/cv-pixel-topology.png"});
  if (!values.length) {
    assert.equal(preview.review.state, "automatic");
    assert.equal(preview.plan, undefined);
    assert.equal(await page.locator("#plan-json").inputValue(), original);
    assert.deepEqual(errorLogs, []);
    console.log(JSON.stringify({image, state:preview.review.state, status:preview.status,
      rooms:preview.review.geometry.rooms.length, walls:preview.review.geometry.walls.length,
      openings:preview.review.geometry.openings.length}));
    return;
  }
  await page.uncheck("#img-fit");
  await page.check("#img-detections");
  if (process.env.ARCHIGEN_REVIEW_CHECK === "1") {
    await page.click("#img-open-review");
    const roomIds = preview.analysis.detections.flatMap((item, i) => item.kind === "room" ? [i] : []);
    for (const id of roomIds) {
      await page.selectOption("#img-target", String(id));
      await page.click("#img-remove");
    }
    const partial = page.waitForResponse(res => res.url().endsWith("/api/plan/import"));
    await page.click("#img-check");
    const draft = await (await partial).json();
    assert.equal(draft.review.state, "correction_required");
    assert.equal(draft.review.edits.length, roomIds.length);
    assert.equal(draft.review.geometry.rooms.length, 0);
    assert.ok(!draft.plan && await page.isHidden("#img-export"));
    assert.ok(await page.isVisible("#img-review") && await page.isVisible("#img-diagnostics"));
    for (const id of roomIds) await page.click("#img-undo");
    const [left, top, right, bottom] = preview.review.geometry.rooms[0];
    await page.selectOption("#img-target", String(roomIds[0]));
    await page.click("#img-split-x");
    const midpoint = await overlay.evaluate((el, [x,y]) =>
      new DOMPoint(x,y).matrixTransform(el.getScreenCTM()).toJSON(), [(left+right)/2, (top+bottom)/2]);
    await page.mouse.click(midpoint.x, midpoint.y);
    assert.equal(await page.locator('#img-target option[value^="added-"]').count(), 1);
    await page.click("#img-undo");
    assert.equal(await page.locator('#img-target option[value^="added-"]').count(), 0);
    await page.click("#img-check");
    await page.waitForSelector("#img-review-title:text('Vérification du plan')");
    const bay = preview.review.geometry.openings[0];
    const [a,b] = bay.points;
    const along = a[0] === b[0] ? 1 : 0, across = 1-along;
    const parentIndex = preview.review.geometry.walls.findIndex(([s,e]) =>
      s[across] === a[across] && e[across] === b[across] && s[along] <= a[along] && e[along] >= b[along]);
    assert.ok(parentIndex >= 0);
    await page.selectOption("#img-target", bay.kind);
    await page.selectOption("#img-parent", String(parentIndex));
    await page.click("#img-draw");
    await overlay.scrollIntoViewIfNeeded();
    for (const p of [a,b]) {
      const coords = await overlay.evaluate((el,[x,y]) => new DOMPoint(x,y).matrixTransform(el.getScreenCTM()).toJSON(),p);
      await page.mouse.click(coords.x, coords.y);
    }
    // Deliberate duplicate must produce feedback without changing the displayed plan.
    const pending = page.waitForResponse(res => res.url().endsWith("/api/plan/import"));
    await page.click("#img-check");
    const checked = await (await pending).json();
    assert.ok(checked.analysis.diagnostics.some(d => d.code === "overlapping_openings"));
    assert.ok(checked.review.edits.length === 1 && !checked.plan);
    assert.equal(await page.inputValue("#plan-json"), original);
    assert.equal(await page.locator("#img-export").isVisible(), false);
    await page.click("#img-undo");
    assert.equal(await page.locator("#img-undo").isDisabled(), true);
  }
  const editsFile = process.env.ARCHIGEN_IMPORT_EDITS;
  if (editsFile) {
    assert.equal(preview.review.state, "correction_required");
    const {edits} = JSON.parse(await readFile(editsFile, "utf8"));
    for (const edit of edits) {
      await page.selectOption("#img-target", String(edit.target ?? edit.kind));
      if (edit.action === "remove") {
        await page.click("#img-remove");
        continue;
      }
      await page.click("#img-draw");
      await overlay.scrollIntoViewIfNeeded();
      for (const point of edit.corners) {
        const position = await overlay.evaluate((node, [x,y]) =>
          new DOMPoint(x,y).matrixTransform(node.getScreenCTM()).toJSON(), point);
        await page.mouse.click(position.x, position.y);
      }
    }
    assert.equal(await overlay.locator(".scale-marker").count(), 0);
    await stage.screenshot({path: output + "/cv-corrections.png"});
  }
  for (const [x,y] of [[x1,y1],[x2,y2]]) {
    const coords = await overlay.evaluate((node, [px,py]) => {
      const rect = node.getBoundingClientRect();
      const size = node.viewBox.baseVal;
      return {x: px / size.width * rect.width, y: py / size.height * rect.height};
    }, [x,y]);
    await overlay.click({position: coords});
  }
  await page.waitForSelector("#img-overlay .scale-reference", {state: "attached"});

  await page.click("#img-reset");
  assert.equal(await overlay.locator(".scale-reference").count(), 0);
  // Reset was exercised above. Recreate the reference using the same image coordinates.
  for (const [x,y] of [[x1,y1],[x2,y2]]) {
    await overlay.scrollIntoViewIfNeeded();
    const coords = await overlay.evaluate((node, [px,py]) => new DOMPoint(px,py)
      .matrixTransform(node.getScreenCTM()).toJSON(), [x,y]);
    await page.mouse.click(coords.x, coords.y);
  }
  await page.fill("#img-dim", String(metres));
  const result = await waitImport();
  if (process.env.ARCHIGEN_IMPORT_ARTIFACT_DIR)
    await writeFile(output + "/import-response.json", JSON.stringify(result, null, 2));
  assert.ok(result.plan, JSON.stringify(result.analysis?.diagnostics));
  assert.equal(result.review.state, editsFile ? "assisted" : "automatic");
  if (editsFile) assert.match(result.plan.plan_id, /^import-assisted-/);
  assert.equal(result.plan.source, "imported");
  assert.equal(result.plan.import_metadata.scale_status, "calibrated");
  await page.waitForFunction(id => JSON.parse(document.querySelector("#plan-json").value).plan_id === id, result.plan.plan_id);
  await page.waitForSelector('#view3d[data-state="ready"] canvas');
  await page.waitForSelector("#plan-warnings li");
  assert.notEqual(await page.locator("#plan-json").inputValue(), original);
  await page.locator("#plan-view").screenshot({path: output + "/cv-03-plan-2d.png"});
  await page.locator("#plan-json").screenshot({path: output + "/cv-04-json.png"});
  await page.locator("#view3d").screenshot({path: output + "/cv-05-maquette.png"});
  const planPath = process.env.ARCHIGEN_IMPORT_ARTIFACT_DIR ? output + "/plan.json"
    : output + "/../cv-browser-plan.json";
  await writeFile(planPath, JSON.stringify(result.plan, null, 2));
  const downloadPromise = page.waitForEvent("download");
  await page.click("#img-export");
  const download = await downloadPromise;
  assert.deepEqual(JSON.parse(await readFile(await download.path(), "utf8")), result.plan);
  if (economic) {
    assert.equal(result.regulation.profile, "MA_HABITAT_ECONOMIQUE");
    assert.ok(result.regulation.missing_information.some(item => item.rule_id === "ECO-HEIGHT"));
    await page.locator("#compliance-evidence > summary").click();
    const space = page.locator(".compliance-space-proof").first();
    await space.locator("summary").click();
    await space.getByLabel("Usage vérifié").selectOption("habitable");
    await space.getByLabel("Hauteur libre mesurée (m)").fill("2.5");
    await space.getByLabel("Source des preuves").fill("Mesure simulée pour le test");
    const evaluation = page.waitForResponse(res => res.url().endsWith("/api/plan/compliance"));
    await page.click("#compliance-reevaluate");
    const checked = await (await evaluation).json();
    assert.ok(checked.regulation.recommended_corrections.some(item =>
      item.rule_id === "ECO-HEIGHT" && item.measured_value === 2.5 && item.required_value === 2.8));
    assert.deepEqual(JSON.parse(await page.locator("#plan-json").inputValue()), result.plan);
  }
  if (process.env.ARCHIGEN_SPACE_COUNT) {
    const count = Number(process.env.ARCHIGEN_SPACE_COUNT);
    const spaces = result.plan.import_metadata.spaces;
    assert.equal(spaces.length, count);
    assert.equal(spaces.flatMap(s => s.room_ids).length, result.plan.rooms.length);
    assert.match(await page.locator("#plan-info").textContent(), new RegExp(`^${count} espaces`));
    assert.ok(!result.warnings.some(w => w.startsWith("Accès depuis l'extérieur")));
    if (process.env.ARCHIGEN_RENAME_CHECK === "1") {
      await page.locator("#img-spaces summary").click();
      await page.locator("#img-space-form input").first().fill("Espace confirmé");
      await page.locator("#img-space-form button").click();
      await page.waitForFunction(() => document.querySelector("#img-status").textContent.includes("Noms enregistrés"));
      assert.equal(await page.locator('#plan-view text[aria-label="Espace confirmé"]').count(), 1);
      const renamed = page.waitForEvent("download");
      await page.click("#img-export");
      const exported = JSON.parse(await readFile(await (await renamed).path(), "utf8"));
      const expected = structuredClone(result.plan);
      expected.import_metadata.spaces[0].name = "Espace confirmé";
      assert.deepEqual(exported, expected);
      await page.waitForSelector('#view3d[data-state="ready"] canvas');
    }
  }
  const validJson = await page.locator("#plan-json").inputValue();
  const validSvg = await page.locator("#plan-view").innerHTML();
  await page.locator("#img-file").setInputFiles({
    name: "corrompu.png", mimeType: "image/png", buffer: Buffer.from("not a PNG")
  });
  const rejected = page.waitForResponse(res => res.url().endsWith("/api/plan/import"), {timeout: 130000});
  await page.click("#btn-import");
  const failure = await rejected;
  assert.equal(failure.status(), 422);
  assert.equal((await failure.json()).error.code, "invalid_image");
  await page.waitForFunction(() => document.querySelector("#img-status").textContent.includes("échoué"));
  assert.equal(await page.locator("#plan-json").inputValue(), validJson);
  assert.equal(await page.locator("#plan-view").innerHTML(), validSvg);
  assert.equal(await page.locator('#view3d[data-state="ready"] canvas').count(), 1);
  assert.ok(await page.isHidden("#view3d"));
  assert.ok(await page.isHidden("#plan-view"));
  assert.deepEqual(errorLogs, []);
  console.log(JSON.stringify({image, rooms:result.plan.rooms.length, walls:result.plan.walls.length,
    openings:result.plan.openings.length, scale:result.plan.import_metadata.meters_per_pixel,
    previewSeconds:preview.seconds, inference:preview.analysis.inference_seconds,
    postprocess:preview.analysis.postprocess_seconds, memoryMiB:preview.analysis.peak_working_set_mib,
    seconds:result.seconds}));
}
try {
  await checkImport();
} finally {
  await browser.close();
}
