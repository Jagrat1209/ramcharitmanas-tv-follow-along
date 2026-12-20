/* Read-only UI test. Recital state stays inside a disposable directory. */
const {chromium} = require("playwright");
const {spawn} = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {createInterface} = require("node:readline");
const load = f => JSON.parse(fs.readFileSync(__dirname+"/"+f,"utf8"));

async function run() {
  const server = spawn(".venv-audio/Scripts/python.exe",["-u","-c",[
    "from pathlib import Path",
    "from tempfile import TemporaryDirectory",
    "from zipfile import ZipFile",
    "import threading",
    "from paath import HOST, INK_PATH, PaathServer, PaathHandler, Recital",
    "with TemporaryDirectory() as tmp, ZipFile(INK_PATH) as ink, PaathServer((HOST,0), PaathHandler) as s:",
    " s.recital=Recital(Path(tmp)/'check.json',rehearsal=True)",
    " s.recital.lab.root=Path('rehearsal/takes').resolve()",
    " s.ink=ink",
    " threading.Thread(target=s.serve_forever,daemon=True).start()",
    " print(s.server_port)",
    " input()",
    " s.shutdown()"
  ].join("\n")],{stdio:["pipe","pipe","inherit"]});
  let browser;
  try {
    const port=(await createInterface({input:server.stdout})[Symbol.asyncIterator]().next()).value;
    const url="http://127.0.0.1:"+port;
    browser=await chromium.launch({channel:"msedge",headless:true,args:["--mute-audio"]});
    const p=await browser.newPage();
    p.setDefaultTimeout(8000);
    const issues=[];
    p.on("pageerror",err=>issues.push(err.message));
    p.on("response",res=>{ if(res.status()>=400) issues.push(res.url()); });
    await p.goto(url+"/listen");
    await p.getByRole("link",{name:"Rehearsals"}).click();
    await p.waitForSelector("#saved:visible");
    for(const file of Object.keys(load("cues-sha256.json"))) {
      const marks=load(file);
      const option=p.locator("#saved option").filter({hasText:marks.reader}).first();
      await p.selectOption("#saved",await option.getAttribute("value"));
      await p.click("#open-saved");
      await p.waitForFunction(label=>document.querySelector("#reader").value===label &&
        !document.querySelector("#results").hidden && document.querySelector("#playback").readyState>=1,marks.reader);
      assert.equal(await p.locator("#marks li").count(), marks.marks.length);
      assert.equal(await p.locator("#intervals li").count(), marks.intervals.length);
      assert.equal(await p.inputValue("#split"),"tuning");
      if(marks.marks.length>1) {
        await p.locator("#outcomes button").first().click();
        const t=await p.locator("#playback").evaluate(a=>a.currentTime);
        assert(Math.abs(t-marks.marks[1].at_s+1)<.1);
      }
      console.log(file,"ok");
    }
    assert.deepEqual(issues,[]);
  } finally { if(browser) await browser.close(); server.stdin.end("stop\n"); }
}
run().catch(e=>{console.error(e); process.exitCode=1;});
