import assert from "node:assert/strict";
import {mkdir} from "node:fs/promises";
import {chromium} from "playwright-core";
import {samplePlan, contours} from "../js/roof-fixtures.js";

const out=process.env.ARCHIGEN_ROOF_ARTIFACT_DIR ?? ".local-review/roofs";
await mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,channel:process.env.BROWSER_CHANNEL || "msedge",
  executablePath:process.env.BROWSER_EXECUTABLE});
try {
  const page=await browser.newPage({viewport:{width:1280,height:880},deviceScaleFactor:1,reducedMotion:"reduce"});
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("console",m=>{if(m.type()==="error") errors.push(m.text());});
  await page.route("**/viewer/scene.js",async route=>{
    const response=await route.fetch();
    const body=(await response.text()).replace("this.host = host;","this.host = host; window.roofScene=this;");
    await route.fulfill({response,body});
  });
  const visibility=()=>page.evaluate(()=>{
    const scene=window.roofScene;
    return [scene.roof.root.visible,scene.model.interior.ceiling.visible,
      scene.model.interior.ceiling.children.some(mesh=>mesh.castShadow)];
  });
  await page.goto((process.env.ARCHIGEN_URL ?? "http://127.0.0.1:8000")+"/?exemple=v2");
  const ready=()=>page.waitForSelector('#view3d[data-state="ready"] canvas');
  const option=(key,value)=>page.selectOption('[data-appearance="'+key+'"]',value);
  const view=key=>page.click('[data-view="'+key+'"]');
  const shot=async name=>{
    await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
    await page.locator("#view3d canvas").screenshot({path:out+"/"+name+".png"});
  };
  await ready();
  const original=await page.inputValue("#plan-json");
  await page.click('[data-mode="realistic"]');
  await page.uncheck('#view3d input[data-layer="furniture"]');
  for(const style of ["moderne","traditionnel","mediterraneen","minimaliste"]){
    await option("style",style);await view("iso");await shot("style-"+style);
    assert.equal(await page.inputValue("#plan-json"),original);
  }
  await option("style","moderne");
  assert.deepEqual(await visibility(),[true,true,false]);
  await page.check('#view3d input[data-layer="cut"]');
  assert.deepEqual(await visibility(),[false,false,false]);
  await shot("cutaway-no-phantom-roof");
  await page.uncheck('#view3d input[data-layer="cut"]');
  assert.deepEqual(await visibility(),[true,true,false]);
  async function load(plan){
    await page.evaluate(raw=>{
      const freeze=o=>{if(o && typeof o==="object"){Object.values(o).forEach(freeze);Object.freeze(o);}};
      freeze(raw);
      document.dispatchEvent(new CustomEvent("plan-changed",{detail:raw}));
    },plan);
    await ready();
  }
  for(const key of Object.keys(contours)){
    await load(samplePlan(key));
    for(const profile of ["flat","gable","hip"]){
      await option("profile",profile);await view("iso");
      assert.doesNotMatch(await page.locator("[data-provenance]").innerText(),/indisponible|non vérifié/);
      await shot(key+"-"+profile);
      await view("top");await shot(key+"-"+profile+"-aerial");
    }
    await page.uncheck('#view3d input[data-layer="roof"]');await view("iso");await shot(key+"-open");
    await page.check('#view3d input[data-layer="roof"]');
  }
  const shed=samplePlan("rectangle");
  shed.visualization={roof:{kind:"shed",ridge_axis:"y"}};
  await option("profile","auto");await option("style","");
  await load(shed);await view("iso");await shot("rectangle-shed");
  const invalid=samplePlan("U");invalid.walls.pop();invalid.openings.pop();
  await load(invalid);
  assert.match(await page.locator("[data-provenance]").innerText(),/indisponible/);
  assert.deepEqual(await visibility(),[false,true,false]);
  await shot("invalid");
  assert.deepEqual(errors,[]);
  console.log("15 roof and footprint combinations, 4 styles, roof-off and invalid contour passed.");
} finally {await browser.close();}
