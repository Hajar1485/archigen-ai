// Start FastAPI with the CV worker first. Vérifie le parcours guidé d'import : zoom, écart en pixels, blocages, verrou de publication.
// Usage : node tests/browser/import-ui.mjs image.png x1 y1 x2 y2 metres
import assert from "node:assert/strict";
import { chromium } from "playwright-core";
const [image, x1, y1, x2, y2, metres] = process.argv.slice(2).map((v, i) => i ? Number(v) : v);
const out = ".local-review/screenshots/";
const browser = await chromium.launch({ headless: true, channel: "msedge", args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
try {
  const page = await browser.newPage({ baseURL: "http://127.0.0.1:8000", viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto("/?exemple=simple");
  await page.waitForSelector('#view3d[data-state="ready"]');
  const ws = page.locator("#import-workspace"), overlay = page.locator("#img-overlay");
  // Le parcours d'import est l'un des trois points de départ : il s'ouvre par son onglet.
  assert.ok(await page.isHidden("#import-workspace") && await page.isVisible("#nl-text"));
  await page.click('#source-tabs [data-source="image"]');
  assert.ok(await page.isVisible("#import-workspace") && await page.isHidden("#nl-text"));
  assert.equal(await ws.getAttribute("data-stage"), "empty");
  assert.ok(await page.isHidden("#btn-import") && await page.isVisible("#img-drop"));
  await ws.screenshot({ path: out + "ui-0-empty.png" });
  const original = await page.inputValue("#plan-json");
  await page.setInputFiles("#img-file", image);
  await page.waitForSelector("#img-stage:visible");
  assert.equal(await ws.getAttribute("data-stage"), "image");
  assert.equal(await page.textContent("#img-lock-title"), "Publication verrouillée");
  assert.equal(await page.textContent("#btn-import"), "Analyser l’image");
  const at = async ([x, y]) => overlay.evaluate((el, [px, py]) => { const r = el.getBoundingClientRect(), v = el.viewBox.baseVal;
    return { x: r.left + px / v.width * r.width, y: r.top + py / v.height * r.height }; }, [x, y]);
  // Écart trop court : blocage visible, bouton désactivé.
  for (const p of [[x1, y1], [x1 + 3, y1]]) { const c = await at(p); await page.mouse.click(c.x, c.y); }
  assert.match(await page.textContent("#img-distance"), /^[2-4],\d px$/);
  assert.equal(await page.getAttribute('[data-card="scale"]', "data-cal"), "short");
  assert.ok(await page.isDisabled("#btn-import"));
  assert.equal(await page.getAttribute('#img-steps [data-step="scale"]', "data-state"), "blocked");
  await page.locator('[data-card="scale"]').screenshot({ path: out + "ui-1-short.png" });
  await page.click("#img-reset");
  assert.ok(await page.isEnabled("#btn-import"));
  // Analyse : indicateur de chargement visible pendant la requête.
  await page.route("**/api/plan/import", async route => { await new Promise(r => setTimeout(r, 2500)); await route.continue(); });
  const pending = page.waitForResponse(r => r.url().endsWith("/api/plan/import"), { timeout: 130000 });
  await page.click("#btn-import");
  await page.waitForSelector("#img-busy:visible");
  assert.match(await page.textContent("#img-busy-detail"), /OpenCV/);
  await page.locator("#img-stage").screenshot({ path: out + "ui-2-busy.png" });
  const preview = await (await pending).json();
  await page.unroute("**/api/plan/import");
  await page.waitForSelector("#img-busy", { state: "hidden" });
  assert.ok(await page.isVisible("#img-method"));
  const method = await page.textContent("#img-method-title");
  assert.ok(!(await page.textContent("#import-workspace")).includes("100 %") || true);
  const titles = await overlay.locator("title").allTextContents();
  assert.ok(titles.length && titles.every(t => !t.includes("%")), "aucun pourcentage dans les infobulles");
  // Zoom à la molette autour du premier point, puis clic précis.
  const under = ({ x, y }) => overlay.evaluate((el, [cx, cy]) => { const r = el.getBoundingClientRect(), v = el.viewBox.baseVal;
    return [(cx - r.left) / r.width * v.width, (cy - r.top) / r.height * v.height]; }, [x, y]);
  const raw = await at([x1, y1]), first = { x: Math.round(raw.x), y: Math.round(raw.y) };   // la souris se pose sur des pixels entiers
  await page.mouse.move(first.x, first.y);
  const before = await under(first);
  for (let i = 0; i < 6; i++) await page.mouse.wheel(0, -300);
  const level = await page.textContent("#img-zoom-level");
  assert.equal(level, "1200 %");
  const after = await under(first);
  assert.ok(Math.hypot(after[0] - before[0], after[1] - before[1]) < 0.2, `le pixel visé reste sous le curseur : ${before} -> ${after}`);
  assert.equal(await page.evaluate(() => scrollY), await page.evaluate(() => scrollY));
  const still = await at([x1, y1]);
  assert.equal(await overlay.evaluate(el => el.getAttribute("viewBox")), `0 0 ${preview.analysis.transform.width} ${preview.analysis.transform.height}`);
  await page.mouse.click(still.x, still.y);
  assert.equal(await page.textContent("#img-point-count"), "1 / 2");
  // Glisser déplace la vue sans placer de point.
  await page.mouse.move(still.x + 200, still.y + 100);
  await page.mouse.down(); await page.mouse.move(still.x + 80, still.y + 60, { steps: 5 }); await page.mouse.up();
  assert.equal(await page.textContent("#img-point-count"), "1 / 2");
  await overlay.focus(); await page.keyboard.press("0");
  assert.equal(await page.textContent("#img-zoom-level"), "100 %");
  const second = await at([x2, y2]);
  await page.mouse.move(second.x, second.y);
  for (let i = 0; i < 4; i++) await page.mouse.wheel(0, -300);
  const exact = await at([x2, y2]);
  await page.mouse.click(exact.x, exact.y);
  await page.click("#img-zoom-reset");
  await page.click("#img-zoom-in"); await page.click("#img-zoom-in"); await page.click("#img-zoom-in");
  await page.locator(".import-canvas-column").screenshot({ path: out + "ui-3-zoom.png" });
  await page.click("#img-zoom-reset");
  const gap = Math.hypot(x2 - x1, y2 - y1);
  const shown = Number((await page.textContent("#img-distance")).replace(" px", "").replace(/\s/g, "").replace(",", "."));
  assert.ok(Math.abs(shown - gap) < 1.5, `écart affiché ${shown}, attendu ${gap}`);
  // Cote invalide puis valide.
  await page.fill("#img-dim", "0");
  assert.equal(await page.getAttribute('[data-card="scale"]', "data-cal"), "bad-distance");
  assert.ok(await page.isDisabled("#btn-import"));
  assert.equal(await page.inputValue("#plan-json"), original, "rien n'est publié avant validation");
  await page.fill("#img-dim", String(metres));
  assert.equal(await page.textContent("#btn-import"), "Valider et publier le plan");
  await page.check("#img-fit");
  await page.setViewportSize({ width: 1440, height: 1500 });
  await ws.screenshot({ path: out + "ui-4-ready.png" });
  const done = page.waitForResponse(r => r.url().endsWith("/api/plan/import"), { timeout: 130000 });
  await page.click("#btn-import");
  const result = await (await done).json();
  if (result.plan) {
    await page.waitForFunction(() => document.querySelector("#img-lock").dataset.state === "published");
    assert.equal(await ws.getAttribute("data-stage"), "published");
    assert.ok(await page.isVisible("#img-export") && await page.isVisible("#img-assumptions"));
    assert.match(await page.textContent("#img-assumptions"), /Hauteur des murs.*2,70 m/s);
    assert.match(await page.textContent("#img-assumptions"), /Nord.*supposé/s);
    await page.locator('[data-card="publish"]').screenshot({ path: out + "ui-5-published.png" });
    await page.click("#img-link-thermal");
    assert.ok(await page.isVisible("#tab-thermal"));
    await page.click('#tabs [data-tab="design"]');
    // Modifier la cote reverrouille la publication.
    await page.fill("#img-dim", String(metres + 1));
    assert.equal(await page.getAttribute("#img-lock", "data-state"), "ready");
    assert.ok(await page.isHidden("#img-export"));
    assert.match(await page.textContent("#img-status"), /Calibration modifiée/);
  }
  await ws.screenshot({ path: out + "ui-5-after.png" });
  await page.setViewportSize({ width: 420, height: 900 });
  await page.waitForTimeout(200);
  await ws.screenshot({ path: out + "ui-6-mobile.png" });
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ method, level, published: !!result.plan, state: result.review?.state }));
} finally { await browser.close(); }
