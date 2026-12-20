"use strict";
const $ = id => document.getElementById(id);
const text = (id,value) => { $(id).textContent=value; };
const show = (id,visible) => { $(id).hidden=!visible; };
const labels={k9:"K9 · Both singers",room:"Laptop · Room sound"};
const keys=Object.keys(labels);
const fmt=s=>[Math.floor(s/60),Math.floor(s%60)].map(n=>String(n).padStart(2,"0")).join(":");
const date=t=>new Date(t.created).toLocaleString();
const noteIds={singers:"singers",sound:"noise",actual:"actual",comments:"comments"};
let plans=[],takes=[],devices=[],plan,index=0,take=null,state={mode:"idle"},busy=false,dirty=false;
let revision=0,saveTimer,saveChain=Promise.resolve(),timer;
const active=()=>state.mode!=="idle";
const recording=()=>state.mode==="recording";
const reviewing=()=>take && !active();
const ids=()=>Object.fromEntries(keys.map(k=>[k,$(k).value===""?null:Number($(k).value)]));
const values=()=>Object.fromEntries(Object.entries(noteIds).map(([k,id])=>[k,$(id).value]));
const el=(tag,value)=>{const e=document.createElement(tag);e.textContent=value;return e;};

function warn(message=""){
  text("alert",message);
  show("alert",Boolean(message));
}
async function api(op,body={}){
  const r=await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-Paath":"recorder"},body:JSON.stringify({op,...body})});
  const data=await r.json();
  if(!r.ok) throw Error(data.error);
  return data;
}
async function action(fn){
  if(busy)return;
  busy=true;
  warn();
  syncControls();
  try{await fn();}
  catch(e){warn(e.message);}
  finally{busy=false;syncControls();}
}
function fillNotes(notes={}){
  clearTimeout(saveTimer);
  for(const [k,id] of Object.entries(noteIds))$(id).value=notes[k]||"";
  revision++;
  dirty=false;
  text("savedNote",take?"Saved locally":"");
}
function save(){
  clearTimeout(saveTimer);
  if(!take||!dirty)return saveChain;
  const rev=revision,id=take.id,notes=values();
  text("savedNote","Saving…");
  saveChain=saveChain.catch(()=>{}).then(async()=>{
    const updated=await api("save",{id,notes});
    if(take?.id===id && rev===revision){
      take=updated;
      dirty=false;
      text("savedNote","Saved locally");
    }
  }).catch(e=>{text("savedNote","Save failed");throw e;});
  return saveChain;
}
for(const id of Object.values(noteIds)){
  $(id).oninput=()=>{
    dirty=true;revision++;
    if(!take){text("savedNote","Saved when you record");return;}
    clearTimeout(saveTimer);
    text("savedNote","Editing…");
    saveTimer=setTimeout(()=>save().catch(e=>warn(e.message)),450);
  };
}
function nav(){
  const done=new Set(takes.filter(t=>t.status==="submitted").map(t=>t.plan.id));
  text("count",takes.filter(t=>t.status!=="recording").length);
  $("plans").replaceChildren(...plans.map((p,i)=>{
    const btn=el("button","");
    const label=el("span",p.title);
    label.append(el("small",p.time));
    btn.append(el("i",done.has(p.id)?"✓":p.id==="group"?"॥":"…"),label);
    btn.setAttribute("aria-pressed",p.id===plan.id);
    btn.classList.toggle("done",done.has(p.id));
    btn.onclick=()=>action(()=>newTake(p));
    return btn;
  }));
}
function promptCard(){
  const c=plan.cards[index],last=index===plan.cards.length-1;
  text("eyebrow",reviewing()?"Requested reading":"Alternating Paath");
  text("title",plan.title);
  text("duration",plan.time);
  text("task",plan.task);
  text("sound",plan.sound);
  text("form",c.form);
  $("paper").classList.toggle("doha",c.form==="दोहा");
  text("page",c.kand?c.kand+" · p. "+c.printed_pages.join("–"):plan.id==="check"?(15*index)+"–"+(15*(index+1))+" s":"");
  $("lines").lang=/[\u0900-\u097F]/.test(c.lines[0])?"hi":"en";
  $("lines").replaceChildren(...c.lines.map(x=>el("div",x)));
  show("refrain",!!c.refrain);
  $("refrain").replaceChildren(...(c.refrain||[]).map(x=>el("div",x)));
  text("tip",c.tip||"");
  text("step",(index+1)+" of "+plan.cards.length);
  text("guide",plan.cards.length===1?"Add your opening words in Take notes.":
    "Use ← and → to follow along, or leave the recorder running while the singers read from the PDF.");
  $("prev").disabled=index===0;
  $("next").disabled=last;
  document.querySelector(".pager").hidden=plan.cards.length===1;
}
function move(n){
  if(busy||!plan||index+n<0||index+n>=plan.cards.length)return;
  index+=n;
  promptCard();
  if(recording())api("mark",{id:state.id,index}).catch(e=>warn(e.message));
}
$("prev").onclick=()=>move(-1);
$("next").onclick=()=>move(1);
document.addEventListener("keydown",e=>{
  if(e.repeat||e.altKey||e.ctrlKey||e.metaKey||$("drawer").open||e.target.closest("input,textarea,select,audio,[contenteditable]"))return;
  if(e.key==="ArrowLeft"||e.key==="ArrowRight"){
    e.preventDefault();move(e.key==="ArrowLeft"?-1:1);
  }
});

function buildDevices(selected){
  $("devices").replaceChildren();
  for(const k of keys){
    const label=el("label",labels[k]);
    const value=el("span","Off");value.id=k+"Value";value.className="level";
    const select=el("select","");select.id=k;
    select.add(new Option("Off — omit this input",""));
    for(const d of devices)select.add(new Option(d.name,d.id));
    const choice=selected?.[k]||devices.find(d=>k==="k9"?/USB2\.0 Device/i.test(d.name):/Microphone Array/i.test(d.name));
    select.value=choice?.id??"";
    select.onchange=syncControls;
    const meter=el("div","");meter.className="meter";meter.id=k+"Meter";
    meter.append(el("div",""));
    label.append(value,select,meter);
    $("devices").append(label);
  }
}
function syncControls(){
  if(!$("k9"))return;
  const selected=ids(),n=keys.filter(k=>selected[k]!==null).length;
  const both=n===2,duplicate=both && selected.k9===selected.room;
  document.body.classList.toggle("live",active());
  document.body.classList.toggle("reviewing",!!reviewing());
  for(const btn of $("plans").children)btn.disabled=busy||active();
  for(const id of ["library","refresh","k9","room","back","submit","continue"])$(id).disabled=busy||active();
  for(const id of ["start","test"]){
    show(id,!active());
    $(id).disabled=busy||!n||duplicate;
  }
  show("inputs",!reviewing());
  show("review",!!reviewing());
  show("submitArea",!!reviewing()&&take.seconds>0);
  show("stop",active());
  $("stop").disabled=busy;
  text("stop",recording()?"■ Stop & review":"Stop test");
  text("start",both?"● Start recording":"● Record one input");
  text("deviceTip",duplicate?"Choose two different microphones.":!n?"Connect a microphone and click Refresh.":
    !both?(selected.k9===null?"K9 is off. Connect the receiver and click Refresh.":"Room mic is off.")+" Only one track will be saved.":
    "One track per input. Both K9 clips share a single track.");
  text("transportHint",recording()?"Both WAV files and notes stay on this PC. Stop within 60 minutes.".replace("Both WAV files",both?"Both WAV files":"Audio"):
    active()?"Speak into each mic. Look for green bars. This test saves nothing.":"Test levels without saving. Start records the selected inputs.");
  if(reviewing()){
    const done=take.status==="submitted";
    show("mixChoice",!take.mixes);
    show("mixPicker",!!take.mixes);
    text("submit",done&&!take.mixes&&$("addMixes").checked?"Make background copies":done?"Update submitted notes":"Submit take locally");
    show("continue",done);
    text("continue","Record another take");
    text("submitHint",done?(take.mixes?"Original and three simulated versions saved. Use Listen back to compare.":"Submitted on this PC. You can still edit your notes."):"The audio is already saved as a draft. Submit to mark it ready for review.");
  }
  if(!active())meters();
}
function meters(){
  for(const k of keys){
    const m=state.meters?.[k],v=m?.peak||0;
    const db=Math.round(20*Math.log10(Math.max(.0001,v)));
    const bar=$(k+"Meter").firstChild;
    bar.style.width=(Math.max(0,Math.min(100,100+db*1.67)))+"%";
    bar.classList.toggle("hot",v>.97);
    text(k+"Value",!$(k).value?"Off":!m?"Standby":v>.97?"Too loud":db<-60?"Very quiet":db+" dB");
  }
  text("time",fmt(state.seconds||0));
  text("status",recording()?"● Recording":active()?"Testing · no recording":"Ready");
}
function stopPlayback(){
  $("players").querySelectorAll("audio").forEach(a=>a.pause());
  $("players").replaceChildren();
}
function defaultMixes(){
  $("addMixes").checked=plan.id!=="check" && !["Tabla and bells","Instruments and room noise"].includes($("noise").value);
}
$("noise").addEventListener("change",()=>{if(reviewing()){defaultMixes();syncControls();}});
$("addMixes").onchange=syncControls;
$("version").onchange=()=>{
  const level=$("version").value;
  for(const a of $("players").querySelectorAll("audio")){
    const at=a.currentTime;
    a.pause();
    a.src="/audio/"+take.id+"/"+a.dataset.feed+(level?"-"+level:"")+".wav";
    a.currentTime=at;
  }
};
function review(item){
  stopPlayback();
  take=item;plan=item.plan;index=0;
  fillNotes(item.notes);
  defaultMixes();
  $("version").value="";
  $("noteBody").open=true;
  text("takeDate",date(item)+" · "+fmt(item.seconds)+" · "+item.status);
  const warnings=[item.warning];
  for(const [k,d] of Object.entries(item.devices)){
    const a=document.createElement("audio");
    a.dataset.feed=k;
    a.controls=true;a.preload="metadata";a.src="/audio/"+item.id+"/"+k+".wav";
    a.onplay=()=>{for(const other of $("players").querySelectorAll("audio"))if(other!==a)other.pause();};
    const track=el("div","");
    track.append(el("strong",labels[k]),el("small",d.name),a);
    $("players").append(track);
    const q=item.quality?.[k];
    if(!q)continue;
    if(q.peak<330)warnings.push(labels[k]+" was very quiet.");
    if(q.clipped_blocks)warnings.push(labels[k]+" hit maximum level. Listen for distortion.");
    if(q.gaps||q.stream_warnings)warnings.push(labels[k]+" had timing gaps. Check playback.");
  }
  text("quality",warnings.filter(Boolean).join(" "));
  nav();promptCard();syncControls();
  window.scrollTo(0,0);
}
async function newTake(p){
  if(take)await save();
  if(!take && dirty && !confirm("Clear the notes for this unrecorded take?"))return;
  stopPlayback();take=null;plan=p;index=0;fillNotes();
  $("noteBody").open=plan.id==="free";
  nav();promptCard();syncControls();
  window.scrollTo(0,0);
}
async function begin(test){
  text("status","Opening inputs…");
  const r=await api(test?"test":"record",{...ids(),plan:plan.id,notes:values()});
  state=r;
  if(!test){
    index=0;take={id:r.id,plan};promptCard();
    window.scrollTo(0,0);
    dirty=true;await save();
  }
  meters();
}
async function finish(auto=false){
  if(take)await save().catch(e=>warn(e.message));
  const r=await api(auto?"list":"stop");
  const prior=state.id;
  state=r;takes=r.takes;
  if(prior){
    const item=takes.find(t=>t.id===prior);
    if(item){
      const keep=values();
      if(dirty){item.notes=keep;review(item);dirty=true;await save();}
      else review(item);
    }
  }
  if(r.message)warn(r.message);
  nav();promptCard();
}
$("test").onclick=()=>action(()=>begin(true));
$("start").onclick=()=>action(()=>begin(false));
$("stop").onclick=()=>action(()=>finish());
$("refresh").onclick=()=>action(async()=>{
  const r=await api("refresh");devices=r.devices;buildDevices();
});
$("submit").onclick=()=>action(async()=>{
  await save();
  const shouldMix=!take.mixes && $("addMixes").checked;
  const item=await api("submit",{id:take.id,notes:values()});
  takes=takes.map(x=>x.id===item.id?item:x);
  take=item;
  text("takeDate",date(item)+" · "+fmt(item.seconds)+" · Submitted");
  text("savedNote","Submitted locally");nav();
  if(shouldMix){
    text("submitHint","Original saved. Making three simulated versions…");
    text("submit","Making background copies…");
    try{
      const result=await api("mix",{id:item.id});
      if(take?.id===item.id)take.mixes=result.mixes;
    }catch(e){
      warn("Original submitted. Background copies could not be made. "+e.message);
    }
  }
});
function again(){
  return action(()=>newTake(plans.find(p=>p.id===plan.id)||plans[0]));
}
$("continue").onclick=again;
$("back").onclick=again;
$("folder").onclick=()=>action(()=>api("folder"));
$("takeFolder").onclick=()=>action(()=>api("folder",{id:take.id}));
$("library").onclick=()=>action(async()=>{
  if(!take&&dirty&&!confirm("Leave your unrecorded notes?"))return;
  if(take)await save();
  const r=await api("list");takes=r.takes;nav();
  text("list",takes.length?"":"Your recordings will appear here.");
  for(const item of takes){
    const b=el("button",item.plan.title+" · "+fmt(item.seconds)+" · "+item.status);
    b.append(el("small",[date(item),item.notes.sound,item.notes.actual.slice(0,90)].filter(Boolean).join(" · ")));
    b.onclick=()=>{$("drawer").close();review(item);};
    $("list").append(b);
  }
  $("drawer").showModal();
});
$("close").onclick=()=>$("drawer").close();
window.addEventListener("beforeunload",e=>{
  if(active()||dirty){e.preventDefault();e.returnValue="";}
});
window.addEventListener("pagehide",()=>{
  if(active())fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-Paath":"recorder"},body:JSON.stringify({op:"stop"}),keepalive:true}).catch(()=>{});
});
async function poll(){
  try{
    if(!busy&&active()){
      const prev=state;
      const r=await api("poll");
      if(!busy&&state===prev){
        if(r.mode==="idle")await action(()=>finish(true));
        else{state=r;meters();}
      }
    }
  }catch(e){warn("Recorder connection lost. Check the console and reopen the recorder. "+e.message);}
  finally{timer=setTimeout(poll,active()?140:400);}
}
async function init(){
  const r=await api("init");
  plans=r.plans;devices=r.devices;takes=r.takes;state=r;
  take=takes.find(t=>t.id===r.id)||null;
  plan=take?.plan||plans[0];
  buildDevices(take?.devices);
  fillNotes(take?.notes);nav();promptCard();syncControls();poll();
}
init().catch(e=>warn("Could not open the recorder. "+e.message));
