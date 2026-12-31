import assert from "node:assert/strict";
import {mkdir,writeFile} from "node:fs/promises";
import {chromium} from "playwright-core";

const baseURL=process.env.ARCHIGEN_URL ?? "http://127.0.0.1:8000";
const output=process.env.ARCHIGEN_WALK_ARTIFACT_DIR ?? ".local-review/walkthrough";
await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,channel:process.env.BROWSER_CHANNEL || "msedge",
  executablePath:process.env.BROWSER_EXECUTABLE});
const observe=async page=>{
  const errors=[];
  page.on("pageerror",error=>errors.push(error.message));
  page.on("console",msg=>{if(msg.type()==="error") errors.push(msg.text());});
  await page.route("**/viewer/scene.js",async route=>{
    const response=await route.fetch();
    const body=(await response.text()).replace("this.host = host;","this.host = host; window.walkScene=this;");
    await route.fulfill({response,body});
  });
  return errors;
};
const paint=page=>page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
const screenshot=(page,name,selector="#view3d .viewer-stage")=>page.locator(selector).screenshot({path:output+"/"+name+".png"});
const pose=page=>page.evaluate(()=>window.walkScene.walk.pose);
async function hold(page,key,predicate){
  await page.keyboard.down(key);
  try{
    if(predicate) await page.waitForFunction(predicate,{},{timeout:7000});
    else await page.waitForTimeout(360);
  } finally {await page.keyboard.up(key);}
}
async function setup(page) {
  await page.goto("/?exemple=simple");
  await page.waitForSelector('#view3d[data-state="ready"] canvas');
  await page.click('[data-mode="realistic"]');
  await page.click("[data-immersive]");
  await page.waitForSelector("[data-walk-panel]:visible");
}
try {
  const desktop=await browser.newPage({baseURL,viewport:{width:1360,height:920},deviceScaleFactor:1});
  const errors=await observe(desktop);
  await setup(desktop);
  const canvas=desktop.locator("#view3d canvas"), room=desktop.locator("[data-room]");
  const canonical=await desktop.inputValue("#plan-json");
  const start=await pose(desktop);
  assert.equal(await desktop.evaluate(()=>window.walkScene.controls.enabled),false);
  assert.ok(start.y<.8 && start.eye>1.44 && start.eye<1.70);
  const recording=process.env.ARCHIGEN_WALK_RECORD && await desktop.evaluate(()=>{
    const canvas=document.querySelector("#view3d canvas");
    const type="video/webm;codecs=vp8";
    if(!canvas.captureStream || !MediaRecorder.isTypeSupported(type)) return false;
    const stream=canvas.captureStream(30);
    const recorder=new MediaRecorder(stream,{mimeType:type,videoBitsPerSecond:2400000});
    const chunks=[];
    recorder.ondataavailable=event=>{if(event.data.size)chunks.push(event.data);};
    window.walkRecording={recorder,stream,chunks};
    recorder.start();
    window.walkScene.invalidate();
    return true;
  });
  await screenshot(desktop,"01-entry");
  await hold(desktop,"ArrowUp");
  assert.ok((await pose(desktop)).y<.88);
  await desktop.keyboard.press("e");
  await desktop.waitForFunction(()=>Math.abs(window.walkScene.walk.world.doors.get("entrance").angle)>1.45);
  assert.ok(await desktop.evaluate(()=>{
    const scene=window.walkScene;
    return scene.model.details.doors.get("entrance").rotation.y===scene.walk.world.doors.get("entrance").angle;
  }));
  await hold(desktop,"z",()=>window.walkScene.walk.pose.y>=2.14);
  assert.match(await room.innerText(),/Séjour.*14,59/);
  await screenshot(desktop,"02-living");
  await hold(desktop,"d",()=>window.walkScene.walk.pose.x>=3.43);
  const area=await canvas.boundingBox();
  await desktop.mouse.move(area.x+area.width*.25,area.y+area.height*.45);
  await desktop.mouse.down();
  await desktop.mouse.move(area.x+area.width*.25+374,area.y+area.height*.45+10,{steps:12});
  await desktop.mouse.up();
  assert.ok(Math.abs((await pose(desktop)).yaw-Math.PI/2)<.12);
  await hold(desktop,"q",()=>window.walkScene.walk.pose.y>=2.81);
  await desktop.keyboard.press("e");
  await desktop.waitForFunction(()=>Math.abs(window.walkScene.walk.world.doors.get("interior").angle)>1.45);
  await hold(desktop,"w",()=>window.walkScene.walk.pose.x>=5.55);
  assert.match(await room.innerText(),/Chambre.*14,59/);
  await screenshot(desktop,"03-bedroom");
  if(recording){
    const data=await desktop.evaluate(async()=>{
      const {recorder,stream,chunks}=window.walkRecording;
      await new Promise(r=>{recorder.onstop=r;recorder.stop();});
      stream.getTracks().forEach(track=>track.stop());
      return await new Promise(resolve=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result.split(",")[1]);
        reader.readAsDataURL(new Blob(chunks,{type:"video/webm"}));
      });
    });
    assert.ok(data.length>30000);
    await writeFile(output+"/walkthrough.webm",Buffer.from(data,"base64"));
  }
  await desktop.keyboard.down("ArrowUp");
  await desktop.waitForTimeout(1450);
  await desktop.keyboard.up("ArrowUp");
  assert.ok((await pose(desktop)).x<6.63);
  await desktop.uncheck('#view3d input[data-layer="furniture"]');
  await canvas.focus();
  await hold(desktop,"w",()=>window.walkScene.walk.pose.x>7.05);
  await screenshot(desktop,"04-unfurnished");
  await desktop.check('#view3d input[data-layer="cut"]');
  assert.equal(await desktop.getAttribute("[data-immersive]","aria-pressed"),"true");
  await desktop.uncheck('#view3d input[data-layer="cut"]');
  await desktop.selectOption("[data-walk-room]","room:living");
  assert.match(await room.innerText(),/Séjour/);
  await desktop.click('[data-view="reset"]');
  assert.equal(await room.innerText(),"");
  await desktop.keyboard.press("Escape");
  assert.equal(await desktop.getAttribute("[data-immersive]","aria-pressed"),"false");
  assert.equal(await desktop.evaluate(()=>document.activeElement.hasAttribute("data-immersive")),true);
  await desktop.click('[data-view="top"]');
  await desktop.waitForFunction(()=>window.walkScene.orbitTransition===null);
  await screenshot(desktop,"05-aerial");
  assert.equal(await desktop.inputValue("#plan-json"),canonical);
  assert.deepEqual(errors,[]);

  const mobile=await browser.newPage({baseURL,viewport:{width:410,height:840},deviceScaleFactor:1,
    isMobile:true,hasTouch:true,reducedMotion:"reduce"});
  const mobileErrors=await observe(mobile);
  await setup(mobile);
  await mobile.locator("#view3d .viewer-stage").scrollIntoViewIfNeeded();
  await mobile.locator("[data-walk-door]").tap();
  await mobile.waitForFunction(()=>Math.abs(window.walkScene.walk.world.doors.get("entrance").angle)>1.45);
  const forward=mobile.locator('[data-walk-move="arrowup"]');
  await forward.scrollIntoViewIfNeeded();
  const pad=await forward.boundingBox();
  const touch=await mobile.context().newCDPSession(mobile);
  await touch.send("Input.dispatchTouchEvent",{type:"touchStart",touchPoints:[{x:pad.x+pad.width/2,y:pad.y+pad.height/2}]});
  try {await mobile.waitForFunction(()=>window.walkScene.walk.pose.y>1.50,{},{timeout:7000});}
  catch(error){
    console.error(await mobile.evaluate(({x,y})=>({hit:document.elementFromPoint(x,y)?.outerHTML,
      width:innerWidth,height:innerHeight,pose:window.walkScene.walk.pose,
      held:[...window.walkScene.walk.touches]}),{x:pad.x+pad.width/2,y:pad.y+pad.height/2}));
    throw error;
  } finally {await touch.send("Input.dispatchTouchEvent",{type:"touchEnd",touchPoints:[]});}
  const surface=mobile.locator("#view3d canvas");
  await surface.evaluate(canvas=>canvas.scrollIntoView({block:"center",behavior:"instant"}));
  const mobileCanvas=await surface.boundingBox();
  const x=mobileCanvas.x+70,y=mobileCanvas.y+mobileCanvas.height*.42,yaw=(await pose(mobile)).yaw;
  assert.ok(await mobile.evaluate(({x,y})=>document.elementFromPoint(x,y)?.matches("#view3d canvas"),{x,y}));
  await touch.send("Input.dispatchTouchEvent",{type:"touchStart",touchPoints:[{x,y}]});
  await touch.send("Input.dispatchTouchEvent",{type:"touchMove",touchPoints:[{x:x+58,y:y+10}]});
  await touch.send("Input.dispatchTouchEvent",{type:"touchEnd",touchPoints:[]});
  await paint(mobile);
  assert.ok(Math.abs((await pose(mobile)).yaw-yaw)>.15);
  await screenshot(mobile,"06-mobile");
  assert.equal(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
  const exit=mobile.locator("[data-exit-walk]");
  await exit.scrollIntoViewIfNeeded();
  await exit.tap();
  await mobile.waitForFunction(()=>!window.walkScene.walk.active,{},{timeout:5000});
  assert.deepEqual(mobileErrors,[]);
  console.log("Desktop and touch walkthroughs, entrance, room passage, furniture collision, cutaway, reset, exit and canonical JSON passed.");
} finally {await browser.close();}
