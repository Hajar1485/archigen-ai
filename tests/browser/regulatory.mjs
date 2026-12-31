// Run uvicorn tests.browser.regulatory_app:app before this test.
import assert from "node:assert/strict";
import {mkdir, readFile} from "node:fs/promises";
import {join} from "node:path";
import {chromium} from "playwright-core";

const baseURL = process.env.ARCHIGEN_URL || "http://127.0.0.1:8000";
const output = process.env.ARCHIGEN_PHASE3_ARTIFACT_DIR || ".local-review/phase3";
await mkdir(output, {recursive:true});
const browser = await chromium.launch({ headless:true, channel:process.env.BROWSER_CHANNEL || "msedge",
  executablePath:process.env.BROWSER_EXECUTABLE, args:["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"] });
try {
  const page = await browser.newPage({baseURL, viewport:{width:1440,height:1020}, deviceScaleFactor:1,reducedMotion:"reduce"});
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const panel = page.locator("#compliance-panel");
  const planJSON = async () => JSON.parse(await page.locator("#plan-json").inputValue());
  const ready = () => page.waitForSelector('#view3d[data-state="ready"] canvas');
  const response = (route, action) => Promise.all([
    page.waitForResponse(res => res.url() === new URL(route, baseURL).href, {timeout:90000}),
    action(),
  ]).then(([result]) => result);
  const screenshot = (selector, name) => page.locator(selector).screenshot({path:join(output, name)});
  const paint = () => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const download = async name => {
    const started = page.waitForEvent("download");
    await page.click("#compliance-download");
    const file = await started;
    assert.equal(file.suggestedFilename(), "archigen-rapport-conformite.pdf");
    const destination = join(output, name);
    await file.saveAs(destination);
    assert.equal((await readFile(destination)).subarray(0, 5).toString(), "%PDF-");
  };

  await page.goto("/");
  await page.fill("#nl-text", "Maison de référence");
  const standard = await response("/api/plan/generate", () => page.click("#btn-generate"));
  assert.ok(standard.ok(), await standard.text());
  assert.deepEqual(standard.request().postDataJSON(), {text:"Maison de référence"});
  await ready();
  assert.ok(await panel.isHidden());
  const legacy = await planJSON();
  const generatedBedroom=legacy.rooms.find(room=>room.type==="bedroom");
  await page.selectOption("[data-walk-room]","room:"+generatedBedroom.id);
  assert.equal(await page.getAttribute("[data-immersive]","aria-pressed"),"true");
  assert.match(await page.locator("[data-room]").innerText(),/chambre.*m²/i);
  await page.click("[data-exit-walk]");
  assert.deepEqual(await planJSON(),legacy);

  // The public layout hides this control. Expose it in this fixture to test the regulated workflow.
  await page.locator(".regulatory-selection").evaluate(section => { section.hidden = false; });
  await page.selectOption("#reg-profile", "MA_HABITAT_ECONOMIQUE");
  await page.click("#btn-generate");
  await page.waitForFunction(() => document.querySelector("#error").textContent.includes("référence officielle"));
  assert.deepEqual(await planJSON(), legacy);
  await page.fill("#reg-designation", "Référence de zonage fictive — scénario de test");
  await page.fill("#reg-coast", "40");
  await page.fill("#reg-coast-source", "Carte du dossier de test");
  await page.locator(".reg-options summary").click();
  await page.fill("#reg-ceiling", "2.4");
  await screenshot(".regulatory-selection", "profil-reglementaire.png");
  await page.fill("#nl-text", "Maison de plain-pied avec une chambre et une cuisine petites");
  const generated = await response("/api/plan/generate", () => page.click("#btn-generate"));
  assert.ok(generated.ok(), await generated.text());
  const proposal = await generated.json();
  assert.equal(proposal.plan.wall_height, 2.8);
  await panel.waitFor();
  const adjustments = page.locator("#compliance-adjustments");
  for (const [label, before, after] of [["Chambre", "6 m²", "9 m²"], ["Cuisine", "3 m²", "5 m²"],
                                      ["Hauteur libre", "2,4 m", "2,8 m"]]) {
    const item = adjustments.locator("li").filter({hasText:label})
      .filter({hasText:before}).filter({hasText:after});
    assert.ok(await item.count(), label);
    assert.ok(await item.first().locator('a[href^="https://"]').count(), label);
  }
  await page.locator("#compliance-requirements summary").click();
  assert.match(await page.locator("#compliance-programs").textContent(), /Demande initiale.*Programme corrigé/s);
  await page.locator("#compliance-requirements summary").click();
  const windowControl = adjustments.locator("li").filter({hasText:"Dimension de baie"}).first();
  await windowControl.getByRole("button", {name:"Localiser"}).click();
  assert.ok(await page.locator('#plan-view [data-element-kind="wall"][data-compliance]').count());
  assert.ok(await page.locator('#plan-view [data-element-kind="opening"][data-compliance]').count());
  await screenshot("#compliance-adjustments", "generation-corrections.png");
  await download("rapport-generation.pdf");

  const beforeFailure = await planJSON();
  await page.fill("#nl-text", "Terrain impossible de 4 m sur 4 m");
  const failure = await response("/api/plan/generate", () => page.click("#btn-generate"));
  assert.equal(failure.status(), 422);
  await page.locator("#compliance-outcome").waitFor();
  assert.match(await page.locator("#compliance-outcome").textContent(), /enveloppe intérieure maximale/);
  assert.ok(await page.locator("#compliance-outcome li").count());
  assert.deepEqual(await planJSON(), beforeFailure);
  await screenshot("#compliance-panel", "demande-infaisable.png");

  const drawing = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 400; canvas.height = 300;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, 400, 300);
    ctx.fillStyle = "#243447";
    for (const bounds of [[45,45,310,10],[45,245,310,10],[45,55,10,190],[345,55,10,190],[195,55,10,190]])
      ctx.fillRect(...bounds);
    ctx.fillStyle = "#fff";
    for (const bounds of [[80,245,40,10],[195,145,10,40],[260,45,50,10]]) ctx.fillRect(...bounds);
    ctx.fillStyle = "#243447"; ctx.font = "15px sans-serif";
    ctx.fillText("Séjour", 98, 122); ctx.fillText("Chambre", 245, 122);
    return canvas.toDataURL().split(",")[1];
  });
  await page.click('[data-source="image"]');
  await page.locator("#img-file").setInputFiles({name:"releve-exemple.png",mimeType:"image/png",buffer:Buffer.from(drawing,"base64")});
  const overlay = page.locator("#img-overlay");
  await overlay.waitFor();
  await overlay.scrollIntoViewIfNeeded();
  for (const point of [[50,50],[350,50]]) {
    const position = await overlay.evaluate((node,[x,y]) => new DOMPoint(x,y).matrixTransform(node.getScreenCTM()).toJSON(), point);
    await page.mouse.click(position.x, position.y);
  }
  await page.fill("#img-dim", "6");
  const imported = await response("/api/plan/import", () => page.click("#btn-import"));
  assert.ok(imported.ok(), await imported.text());
  const raster = await imported.json();
  assert.ok(raster.plan, JSON.stringify(raster));
  assert.equal(raster.regulation.profile, "MA_HABITAT_ECONOMIQUE");
  await panel.waitFor();
  assert.deepEqual(await planJSON(), raster.plan);
  const room = raster.plan.rooms.find(room => room.type === "living");
  const unknown = page.locator('.compliance-filter[data-status="NOT_VERIFIABLE"]');
  await unknown.click();
  assert.match(await page.locator("#compliance-findings").textContent(), /hauteur libre/i);
  await page.locator("#compliance-evidence summary").first().click();
  const spaces = raster.plan.import_metadata.spaces ?? [];
  const livingSpace=spaces.find(space=>space.room_ids.includes(room.id));
  await ready();
  await page.selectOption("[data-walk-room]",livingSpace ? "space:"+livingSpace.id : "room:"+room.id);
  assert.equal(await page.getAttribute("[data-immersive]","aria-pressed"),"true");
  const roomIds=livingSpace?.room_ids ?? [room.id];
  const measured=raster.plan.rooms.filter(item=>roomIds.includes(item.id)).reduce((total,item)=>total+item.w*item.h,0);
  const areaText=measured.toLocaleString("fr-FR",{maximumFractionDigits:2})+" m²";
  assert.ok((await page.locator("[data-room]").innerText()).endsWith(areaText));
  await page.click("[data-exit-walk]");
  assert.deepEqual(await planJSON(),raster.plan);
  await page.selectOption("#compliance-principal",spaces.find(space => space.room_ids.includes(room.id))?.id ?? room.id);
  assert.ok(await page.locator("#compliance-download").isDisabled());
  const reevaluated = await response("/api/plan/compliance", () => page.click("#compliance-reevaluate"));
  const report = (await reevaluated.json()).regulation;
  assert.ok(reevaluated.ok(), await reevaluated.text());
  const areaFinding=report.compliance.findings.find(f=>f.rule_id==="ECO-AREA" && f.status==="NON_COMPLIANT");
  assert.ok(areaFinding);
  assert.equal(areaFinding.required_value,12);
  assert.deepEqual(await planJSON(), raster.plan);
  await page.locator("#compliance-evidence summary").first().click();
  await page.locator('.compliance-filter[data-status="NON_COMPLIANT"]').click();
  const findings=await page.locator("#compliance-findings").textContent();
  const evaluated=areaFinding.measured_value.toLocaleString("fr-FR",{maximumFractionDigits:4})+" "+areaFinding.unit;
  assert.ok(findings.includes(evaluated));
  assert.match(findings,/12 m²/);
  await ready();
  await page.click('#view3d [data-view="top"]');
  await paint();
  const canvas = page.locator("#view3d canvas");
  const ordinary = await canvas.screenshot();
  await page.locator("#compliance-findings").getByRole("button", {name:"Localiser"}).first().click();
  await paint();
  assert.ok(await page.locator('#plan-view [data-compliance="NON_COMPLIANT"]').count());
  const marked = await canvas.screenshot();
  assert.ok(!ordinary.equals(marked), "La surbrillance doit modifier le rendu 3D");
  await screenshot("#view3d", "import-surbrillance-3d.png");
  await screenshot(".plan-results", "import-controles-2d.png");
  await page.uncheck("#compliance-highlight");
  await paint();
  assert.equal(await page.locator("#plan-view [data-compliance]").count(), 0);
  assert.ok(ordinary.equals(await canvas.screenshot()), "Les matériaux originaux doivent réapparaître");
  await download("rapport-import.pdf");

  await page.setViewportSize({width:390,height:844});
  await panel.scrollIntoViewIfNeeded();
  await unknown.click();
  assert.ok(await page.locator("#compliance-findings li").count());
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), "Débordement horizontal mobile");
  await screenshot("#compliance-panel", "controles-mobile.png");
  await page.fill("#img-dim", "5.5");
  assert.ok(await panel.isHidden());
  assert.deepEqual(await planJSON(), raster.plan);
  const recalibrated = await response("/api/plan/import", () => page.click("#btn-import"));
  assert.ok(recalibrated.ok(), await recalibrated.text());
  const revised = await recalibrated.json();
  assert.ok(revised.plan.import_metadata.meters_per_pixel < raster.plan.import_metadata.meters_per_pixel);
  assert.ok(revised.regulation.compliance.findings.some(f => f.status === "NON_COMPLIANT" && f.rule_id === "ECO-AREA"));
  await panel.waitFor();
  assert.deepEqual(errors, []);
  console.log("Génération standard et réglementée, infaisabilité, import calibré, réévaluation, surbrillance 2D/3D réversible, PDF et mobile validés.");
} finally { await browser.close(); }
