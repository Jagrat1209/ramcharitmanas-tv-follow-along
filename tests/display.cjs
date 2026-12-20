/* Run from project root with Playwright and Edge. All saves use a temporary directory. */
const { chromium } = require("playwright");
const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
async function test() {
  const browser = await chromium.launch({channel:"msedge", headless:true, args:["--mute-audio"]});
  const server = spawn(process.env.PYTHON || ".venv-audio/Scripts/python.exe",
    ["-u","tests/display_server.py",process.argv[2] || ".", ...process.argv.slice(4)], {stdio:["pipe","pipe","inherit"]});
  const lines = createInterface({input:server.stdout})[Symbol.asyncIterator]();
  const read = async () => JSON.parse((await lines.next()).value);
  const command = cmd => { server.stdin.write(cmd+"\n"); return read(); };
  try {
    const [port, phonePort, pin] = await read();
    const url = "http://127.0.0.1:"+port;
    const tv = await browser.newPage({viewport:{width:1280,height:720}});
    const issues = [];
    tv.on("pageerror", err => issues.push(err.message));
    tv.on("request", r => {if (!r.url().startsWith(url+"/")) issues.push(r.url());});
    await tv.goto(url+"/tv");
    await tv.waitForSelector('[aria-current=true]');
    await tv.evaluate(() => {
      window.times = {};
      const now = () => performance.timeOrigin+performance.now();
      new MutationObserver(() => {
        const el = document.querySelector('[aria-current=true]');
        const id = el.dataset.step;
        if (window.times[id]) return;
        const obj = window.times[id] = {dom:now()};
        requestAnimationFrame(() => requestAnimationFrame(() => obj.frame = now()));
        Promise.allSettled(document.getAnimations().map(a => a.finished)).then(() => obj.done = now());
      }).observe(document.querySelector(".tv-readings"), {childList:true});
    });
    const results = [];
    if (process.argv.includes("--indicator")) {
      assert.ok(await tv.locator("#tracking-light").isHidden());
      for (const [action,status] of [["estimate","estimated"],["green","confirmed"],["lost","lost"]]) {
        const id = await command(action);
        await tv.waitForSelector('#tracking-light[data-state="'+status+'"]:visible',{timeout:4000});
        // A vertical SVG stroke has zero geometric width, even when painted.
        assert.equal(await tv.locator('#tracking-light path.'+status).evaluate(p=>getComputedStyle(p).display),'block');
        const colors = {confirmed:'rgb(88, 220, 145)',estimated:'rgb(255, 211, 79)',lost:'rgb(255, 103, 103)'};
        assert.equal(await tv.locator('#tracking-light circle').evaluate(p=>getComputedStyle(p).fill),colors[status]);
        assert.equal(await tv.getAttribute("[aria-current=true]","data-step"),id);
        const box = await tv.locator("#tracking-light").boundingBox();
        assert.ok(box.x<55 && box.y>630 && box.width>=16 && box.y+box.height<720);
        if (process.env.PAATH_PREVIEW && action==="estimate")
          await tv.screenshot({path:process.env.PAATH_PREVIEW+"/tv-estimate.png"});
      }
      await command("manual");
      await tv.waitForSelector("#tracking-light",{state:"hidden",timeout:4000});
      assert.deepEqual(issues,[]);
      console.log("Timed TV move, three tracking symbols and manual mode passed.");
      return;
    }
    if (process.argv.includes("--pickups")) {
      const operator = await browser.newPage({viewport:{width:1366,height:768}});
      operator.on("pageerror",err=>issues.push(err.message));
      await operator.goto(url+"/#suggest-controls");
      await operator.waitForSelector("#multi-input:visible");
      await operator.selectOption("#engine","sensitive");
      assert.match(await operator.innerText("#prediction-note"),/false suggestions/);
      await operator.selectOption("#engine","alternating");
      await operator.selectOption("#microphone","0");
      await operator.selectOption("#room-mic","1");
      assert.ok(await operator.locator('#extra-mic option[value="1"]').isDisabled());
      await operator.selectOption("#extra-mic","2");
      await operator.click("#refresh-mics");
      await operator.waitForFunction(()=>!document.querySelector("#test-input").disabled);
      assert.equal(await operator.inputValue("#room-mic"),"1");
      assert.equal(await operator.inputValue("#extra-mic"),"2");
      const before = await tv.locator("[aria-current=true]").getAttribute("data-step");
      await operator.click("#test-input");
      try {
        await operator.waitForSelector("#mic-levels meter:visible",{timeout:7000});
      } catch (error) {
        console.log(await operator.locator("#suggest-controls").innerText(),issues);
        throw error;
      }
      assert.equal(await operator.locator("#mic-levels meter").count(),3);
      assert.equal(await operator.locator("#mic-levels .selected").count(),1);
      await operator.click("#stop-suggest");
      await operator.waitForSelector("#test-input:visible");
      assert.equal(await tv.locator("[aria-current=true]").getAttribute("data-step"),before);
      const phone = await browser.newPage({viewport:{width:375,height:812},isMobile:true});
      phone.on("pageerror",err=>issues.push(err.message));
      const remote = "http://127.0.0.1:"+phonePort;
      const unauthorized = await phone.request.get(remote+"/api/state?live=1");
      assert.equal(unauthorized.status(),401);
      await phone.goto(remote+"/phone");
      await phone.fill("#pin",pin);
      await phone.click("#unlock");
      await phone.waitForSelector("#model:enabled");
      assert.equal(await phone.inputValue("#model"),"indic");
      assert.equal(await phone.locator('#engine option[value=predictive]').count(),0);
      await phone.selectOption("#engine","very_aggressive");
      await operator.waitForFunction(()=>document.querySelector("#engine").value==="very_aggressive");
      await phone.waitForSelector("#engine:enabled");
      assert.equal(await phone.inputValue("#engine"),"very_aggressive");
      await phone.selectOption("#engine","balanced");
      await operator.waitForFunction(()=>document.querySelector("#engine").value==="balanced");
      assert.ok(await phone.isChecked("#timed-fallback"));
      await phone.uncheck("#timed-fallback");
      await operator.waitForSelector("#timed-fallback:not(:checked)");
      assert.equal(await phone.locator('#model option[value="recording"]').count(),0);
      await phone.selectOption("#model","whisper-small");
      await operator.waitForFunction(()=>document.querySelector("#model").value==="whisper-small");
      assert.ok(await operator.locator("#timing-option").isHidden());
      assert.ok(await operator.locator("#engine").isHidden());
      await operator.selectOption("#model","whisper-base");
      await phone.waitForFunction(()=>document.querySelector("#model").value==="whisper-base");
      await phone.reload();
      await phone.waitForFunction(()=>document.querySelector("#model").value==="whisper-base");
      await phone.selectOption("#model","indic");
      await operator.waitForFunction(()=>document.querySelector("#model").value==="indic");
      await phone.selectOption("#engine","safe");
      await operator.waitForFunction(()=>document.querySelector("#engine").value==="safe");
      assert.ok(!await operator.isChecked("#timed-fallback"));
      await operator.check("#timed-fallback");
      await phone.waitForSelector("#timed-fallback:checked");
      if (process.env.PAATH_PREVIEW) {
        for (const [name,page] of [["models-laptop",operator],["models-phone",phone]]) {
          await page.evaluate(()=>scrollTo(0,0));
          await page.screenshot({path:process.env.PAATH_PREVIEW+"/"+name+".png"});
        }
      }
      await phone.click("#suggest-controls summary");
      await phone.waitForFunction(()=>document.querySelector("#extra-mic").value==="2");
      assert.equal(await phone.inputValue("#room-mic"),"1");
      assert.ok(await phone.locator("#practice-options").isHidden());
      const forbidden = await phone.request.post(remote+"/api/suggest",{headers:{Origin:remote},data:{action:"auto"}});
      assert.equal(forbidden.status(),403);
      await phone.selectOption("#engine","balanced");
      await phone.click("#start-suggest");
      await operator.waitForSelector('#live-profiles [data-profile=balanced][aria-pressed=true]');
      assert.ok(await operator.locator("#model").isDisabled());
      await operator.click('[data-profile=safe]');
      await phone.waitForSelector('[data-profile=safe][aria-pressed=true]');
      await phone.uncheck("#timed-fallback");
      await operator.waitForSelector("#timed-fallback:not(:checked)");
      await phone.click('[data-profile=aggressive]');
      await operator.waitForSelector('[data-profile=aggressive][aria-pressed=true]');
      await phone.click('[data-profile=very_aggressive]');
      await operator.waitForSelector('[data-profile=very_aggressive][aria-pressed=true]');
      assert.match(await operator.textContent("#live-summary"),/Very Aggressive/);
      assert.equal(await phone.inputValue("#engine"),"very_aggressive");
      assert.ok(!await operator.isChecked("#timed-fallback"));
      await operator.check("#timed-fallback");
      await phone.waitForSelector("#timed-fallback:checked");
      await operator.click('[data-profile=balanced]');
      await phone.waitForSelector('[data-profile=balanced][aria-pressed=true]');
      await phone.click("#change-auto");
      await operator.waitForFunction(()=>document.querySelector("#suggest-mode").textContent==="Auto");
      await phone.waitForSelector("#mic-levels meter:visible");
      for (const [name,page] of [["laptop",operator],["phone",phone]]) {
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
        if (process.env.PAATH_PREVIEW) {
          await page.locator("#suggest-controls").evaluate(el=>el.scrollIntoView({block:"center"}));
          await page.screenshot({path:process.env.PAATH_PREVIEW+"/"+name+".png"});
        }
      }
      await operator.click("#change-auto");
      await phone.waitForFunction(()=>document.querySelector("#suggest-mode").textContent==="Suggest");
      await phone.click("#suggest-controls summary");
      await phone.click("#manual-now");
      await operator.waitForSelector("#test-input:visible");
      assert.equal(await tv.locator("[aria-current=true]").getAttribute("data-step"),before);
      assert.equal(await operator.inputValue("#engine"),"balanced");
      await operator.goto(url+"/replay");
      await operator.waitForSelector("#saved:visible, #message:visible");
      assert.ok(await operator.locator("#saved").isVisible(),await operator.innerText("#message"));
      await operator.selectOption("#saved",{index:1});
      await operator.click("#open-saved");
      await operator.waitForSelector("#report-list:visible",{timeout:6000});
      assert.equal(await operator.locator("#report-list option").count(),3);
      await operator.selectOption("#report-list","2");
      assert.match(await operator.innerText("#report-label"),/v2\.6\.2/);
      await operator.selectOption("#replay-mode","alternating");
      await operator.selectOption("#replay-mode","sensitive");
      await operator.selectOption("#replay-mode","balanced");
      await operator.uncheck("#replay-fallback");
      await operator.selectOption("#replay-mode","safe");
      assert.ok(!await operator.isChecked("#replay-fallback"));
      await operator.selectOption("#replay-mode","aggressive");
      await operator.selectOption("#replay-mode","very_aggressive");
      assert.ok(!await operator.isChecked("#replay-fallback"));
      await operator.check("#replay-fallback");
      await operator.selectOption("#replay-mode","whisper-base");
      assert.ok(await operator.locator("#replay-timing").isHidden());
      await operator.selectOption("#replay-mode","whisper-small");
      assert.deepEqual(issues,[]);
      console.log("Mocked 3-device selection, refresh, meters and stop passed.");
      return;
    }
    if (process.argv.includes("--practice")) {
      const operator = await browser.newPage();
      await operator.goto(url+"/#suggest-controls");
      operator.on("pageerror",err=>issues.push(err.message));
      await operator.waitForSelector("#practice-auto:visible");
      await operator.selectOption("#engine", "paced");
      await operator.selectOption("#take", "first");
      await operator.click("#practice-auto");
      await operator.waitForFunction(()=>document.querySelector("#suggest-mode").textContent.includes("Auto"));
      await operator.waitForSelector("#phrase-progress:visible",{timeout:30000});
      await operator.waitForFunction(()=>document.querySelector("#suggest-mode").textContent==="Manual",
                                     null,{timeout:120000});
      const measures = await command("measured");
      const times = await tv.evaluate(()=>window.times);
      const {marks} = JSON.parse(fs.readFileSync("rehearsal/reader-a/first-doha.marks.json","utf8"));
      for (const m of measures) {
        const event = times[m.id];
        const expected = marks.find(item=>item.passage_id===m.id);
        const delay = expected ? (m.at_s-expected.at_s)*1000 : null;
        results.push({id:m.id,cue:m.cue,inference_ms:m.inference_ms,save_ms:m.saved_ms-m.recognized_ms,
                      mark_to_decision_ms:delay,decision_to_frame_ms:event.frame-m.recognized_ms,
                      mark_to_frame_ms:expected ? delay+event.frame-m.recognized_ms : null,
                      mark_to_settled_ms:expected ? delay+event.done-m.recognized_ms : null});
      }
      console.table(results);
      fs.writeFileSync(process.argv[3],JSON.stringify(results,null,2),{flag:"wx"});
      assert.deepEqual(issues,[]);
      return;
    }
    for (let i=0;i<16;i++) {
      await delay(120 + (i*97)%347);
      const [id,start,returned] = await command("match");
      await tv.waitForFunction(id => window.times[id]?.done && window.times[id].frame, id,{timeout:4000});
      const times = await tv.evaluate(id => window.times[id], id);
      results.push({id,server:returned-start,dom:times.dom-start,frame:times.frame-start,done:times.done-start});
    }
    for (const k of ["server","dom","frame","done"]) {
      const values = results.map(r=>r[k]).sort((a,b)=>a-b);
      console.log(k, "median", (values[7]+values[8])/2, "max", values[15]);
    }
    assert.deepEqual(issues, []);
    if (process.argv[3]) fs.writeFileSync(process.argv[3], JSON.stringify(results,null,2),{flag:"wx"});
    if (process.argv.includes("--controls")) {
      const operator = await browser.newPage();
      const phone = await browser.newPage({viewport:{width:390,height:844},isMobile:true});
      const current = page => page.locator('[data-slot="current"]').first().getAttribute("data-step");
      const settle = async id => {
        for (const page of [tv,operator,phone])
          await page.waitForSelector(`[data-slot=current][data-step="${id}"]`, {timeout:5000});
      };
      operator.on("requestfailed", req=>console.log(req.url(),req.failure()));
      await operator.goto(url+"/#suggest-controls");
      await operator.locator("#stop-suggest").click();
      await phone.goto("http://127.0.0.1:"+phonePort+"/phone");
      await phone.fill("#pin",pin);
      await phone.click("#unlock");
      const start = results.at(-1).id;
      await settle(start);
      await operator.click(".jump-panel summary");
      await operator.selectOption("#printed-page","24");
      await operator.waitForFunction(() => document.querySelector("#passage")?.options[2]?.value==="baal-doha-04");
      await operator.selectOption("#passage",{index:2});
      const target = await operator.inputValue("#passage");
      await operator.waitForSelector("#destination-verse .book-ink");
      assert.equal(await current(tv),start);
      await operator.click("#jump");
      await settle(target);
      for (const [width,height] of [[1280,720],[1920,1080]]) {
        await tv.setViewportSize({width,height});
        await delay(300);
        assert.ok(await tv.evaluate(() => {
          const blocks = Array.from(document.querySelectorAll(".tv-verse:not(.departing)"));
          const rects = blocks.map(v=>v.getBoundingClientRect());
          const widths = blocks.flatMap(v=>Array.from(v.children,c=>c.getBoundingClientRect().width));
          return blocks.length===5 && Math.min(...widths)>0 && Math.max(...widths)-Math.min(...widths)<1 &&
            rects.every((r,i)=>r.bottom <= innerHeight && r.top >= (i?rects[i-1].bottom:0));
        }));
      }
      await operator.focus("#quick-number");
      await operator.keyboard.press("ArrowRight");
      await delay(350);
      assert.equal(await current(tv),target);
      const next = await operator.locator("[data-slot=next]").getAttribute("data-step");
      await tv.keyboard.down("ArrowRight");
      await settle(next);
      await tv.keyboard.down("ArrowRight");
      await tv.keyboard.up("ArrowRight");
      await delay(300);
      assert.equal(await current(tv),next);
      await phone.click("#previous");
      await settle(target);
      await tv.emulateMedia({reducedMotion:"reduce"});
      await tv.keyboard.press("ArrowDown");
      await tv.waitForFunction(id=>document.querySelector("[aria-current=true]").dataset.step!==id,target);
      assert.equal(await tv.evaluate(()=>document.getAnimations().length),0);
      await tv.keyboard.press("ArrowUp");
      await delay(400);
      assert.ok((await tv.locator(".tv-doha").textContent()).startsWith("दोहा"));
      await tv.context().setOffline(true);
      await delay(1600);
      const held = await current(tv);
      await operator.click("#next");
      await delay(700);
      assert.equal(await current(tv),held);
      const saved = await command("resume");
      assert.notEqual(saved,held);
      await tv.context().setOffline(false);
      await settle(saved);
      await tv.dblclick(".tv-kand");
      await tv.waitForFunction(()=>Boolean(document.fullscreenElement),null,{timeout:3000});
      assert.deepEqual(issues,[]);
      console.log("Controls, navigation, pairing, layout, save, offline recovery and fullscreen passed.");
    }
  } finally {
    server.stdin.end("stop\n");
    await browser.close();
  }
}
test().catch(err=>{console.error(err);process.exitCode=1;});


