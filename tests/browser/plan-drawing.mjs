// Start FastAPI first. Use BROWSER_CHANNEL=chrome or BROWSER_EXECUTABLE for another Chromium.
// Vérifie l'aperçu 2D « plan d'architecte » : portes, fenêtres, cotes, mobilier, export.
// Usage : node tests/browser/plan-drawing.mjs [plans.json]  (plans.json : {nom: Plan} à afficher en plus)
import assert from "node:assert/strict";
import { mkdir, readFile } from "node:fs/promises";
import { chromium } from "playwright-core";

const baseURL = process.env.ARCHIGEN_URL || "http://127.0.0.1:8000";
const output = ".local-review/screenshots";
await mkdir(output, { recursive:true });
const browser = await chromium.launch({ headless:true,
  channel:process.env.BROWSER_CHANNEL || "msedge", executablePath:process.env.BROWSER_EXECUTABLE,
  args:["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"] });
try {
  const page = await browser.newPage({baseURL,viewport:{width:1360,height:920},deviceScaleFactor:2});
  const errors = [];
  page.on("console", msg => {if(msg.type()==="error") errors.push(msg.text());});
  page.on("pageerror", err => errors.push(err.message));
  await page.goto("/");
  const count = selector => page.locator("#plan-view " + selector).count();
  const show = async plan => {
    await page.fill("#plan-json", JSON.stringify(plan));
    await page.click("#btn-validate");
    // Certains plans générés n'ont pas de plan_id : on attend alors le bon nombre de pièces.
    await page.waitForFunction(([id, rooms]) => (!id || document.querySelector("#plan-json").value.includes(id)) &&
      document.querySelectorAll('#plan-view [data-element-kind="room"]').length === rooms, [plan.plan_id, plan.rooms.length]);
    await page.waitForTimeout(300);
    assert.equal(await page.locator("#error").isHidden(), true, await page.locator("#error").textContent());
  };

  const plan = JSON.parse(await readFile("data/examples/residential_v2.json", "utf8"));
  await show(plan);
  const doors = plan.openings.filter(o => o.kind === "door").length;
  const windows = plan.openings.filter(o => o.kind === "window").length;
  assert.equal(await page.inputValue("#plan-style"), "architecte");
  assert.equal(await count(".door-arc"), doors);
  assert.equal(await count(".door-leaf"), doors);
  assert.equal(await count(".window-line"), windows * 4);
  assert.equal(await count(".entrance-mark"), 1);
  assert.equal(await count('[data-element-kind="wall"]'), plan.walls.length);
  assert.equal(await count('[data-element-kind="opening"]'), plan.openings.length);
  assert.equal(await count(".plan-label"), plan.rooms.length);
  for (const side of ["south", "north", "west", "east"])
    assert.ok(await count(`[data-dimension="room"][data-side="${side}"]`) >= 1, side);
  assert.equal(await count('[data-dimension="overall"]'), 2);
  assert.ok(await count("[data-furniture=bed]") >= 2 && await count("[data-furniture=sofa]") === 1 && await count("[data-furniture=counter]") === 1);
  assert.equal(await count(".north") + await count(".scale-bar"), 2);
  // La cote hors tout affichée est celle du nu extérieur du bâtiment.
  const texts = await page.$$eval("#plan-view .dimension-text", list => list.map(t => t.textContent));
  const xs = plan.walls.filter(w => w.exterior).flatMap(w => [w.x1 - w.thickness / 2, w.x2 + w.thickness / 2]);
  assert.ok(texts.includes((Math.max(...xs) - Math.min(...xs)).toFixed(2).replace(".", ",") + " m"), texts.join(" | "));
  await page.locator("#plan-view").screenshot({path:output+"/plan-architecte.png"});

  // Export : SVG autonome et PNG.
  const save = async (button, name, check) => {
    const started = page.waitForEvent("download");
    await page.click(button);
    const file = await started;
    assert.equal(file.suggestedFilename(), name);
    const path = output + "/" + name;
    await file.saveAs(path);
    check(await readFile(path));
  };
  await save("#plan-export-svg", `${plan.plan_id}.svg`, data => {
    const text = data.toString("utf8");
    assert.ok(text.startsWith("<?xml") && text.includes("<svg") && text.includes("door-arc") && !text.includes("data-compliance"));
  });
  await save("#plan-export-png", `${plan.plan_id}.png`, data => assert.equal(data.subarray(1, 4).toString(), "PNG"));
  // Export BIM : fichier IFC4 construit par le serveur, avec un IfcWall par mur du plan.
  await save("#plan-export-ifc", `${plan.plan_id}.ifc`, data => {
    const text = data.toString("utf8");
    assert.ok(text.startsWith("ISO-10303-21;") && text.includes("FILE_SCHEMA(('IFC4'))"));
    assert.equal((text.match(/=IFCWALL\(/g) ?? []).length, plan.walls.length);
    assert.equal((text.match(/=IFCDOOR\(/g) ?? []).length, doors);
    assert.equal((text.match(/=IFCWINDOW\(/g) ?? []).length, windows);
  });

  // Sans mobilier, puis schéma : les éléments d'architecte disparaissent, le plan reste complet.
  await page.uncheck("#plan-furniture");
  assert.equal(await count("[data-furniture]"), 0);
  assert.equal(await count(".door-arc"), doors);
  await page.selectOption("#plan-style", "schema");
  assert.equal(await count(".door-arc") + await count("[data-dimension]"), 0);
  assert.equal(await count('[data-element-kind="opening"]'), plan.openings.length);
  assert.equal(await page.locator("#plan-furniture").isDisabled(), true);
  await page.locator("#plan-view").screenshot({path:output+"/plan-schema.png"});
  await page.selectOption("#plan-style", "architecte");
  await page.check("#plan-furniture");
  assert.ok(await count("[data-furniture]") > 0);

  if (process.argv[2]) {
    for (const [name, extra] of Object.entries(JSON.parse(await readFile(process.argv[2], "utf8")))) {
      await show(extra);
      assert.equal(await count(".door-arc"), extra.openings.filter(o => o.kind === "door" && o.connected_room_ids?.length).length, name);
      await page.locator("#plan-view").screenshot({path:output+"/plan-"+name+".png"});
    }
  }
  assert.deepEqual(errors, []);
  console.log("plan drawing browser checks passed");
} finally {
  await browser.close();
}
