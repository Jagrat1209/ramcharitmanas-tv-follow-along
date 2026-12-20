import { api, hindiNumber } from "./shared.js";

const $ = id => document.getElementById(id);
const audio = $("voice");
const track = $("seek");
const chapters = $("chapters");
const verses = $("verses");
const play = $("play");
let score;
let selected = -1;
let lastPhrase = -1;
let lastBar = 0;
let animation;

function clock(seconds) {
  return Math.floor(seconds / 60) + ":" + String(Math.floor(seconds % 60)).padStart(2, "0");
}

function label(block) {
  return block.form + (block.number ? " " + block.number : "") + " · पृष्ठ " + hindiNumber(block.page);
}

function chapter(heading, title, position) {
  const button = document.createElement("button");
  const meta = document.createElement("span");
  const time = document.createElement("time");
  const name = document.createElement("strong");
  meta.lang = name.lang = "hi";
  meta.textContent = heading;
  time.textContent = clock(position);
  name.textContent = title;
  button.append(meta, time, name);
  button.addEventListener("click", () => seek(position));
  chapters.append(button);
}

function prepareWave(buffer) {
  const samples = buffer.getChannelData(0);
  const count = Math.min(185, Math.floor($("wave").clientWidth / 4));
  const width = Math.floor(samples.length / count);
  const energy = [];
  for (let i = 0; i < count; i++) {
    let power = 0;
    for (let k = i * width; k < (i + 1) * width; k += 4) power += samples[k] ** 2;
    energy.push(Math.sqrt(power));
  }
  const peak = Math.max(0.001, ...energy);
  for (const value of energy) {
    const bar = document.createElement("i");
    bar.style.height = (9 + 91 * value / peak) + "%";
    $("wave").append(bar);
  }
}

function render() {
  if (!score) return;
  const t = audio.currentTime;
  const ratio = Math.min(1, t / score.duration);
  track.value = t;
  track.setAttribute("aria-valuetext", clock(t));
  $("elapsed").textContent = clock(t);
  $("cursor").style.left = (ratio * 100) + "%";
  const bars = $("wave").children;
  const nextBar = Math.floor(ratio * bars.length);
  for (let k = Math.min(lastBar, nextBar); k < Math.max(lastBar, nextBar); k++) {
    bars[k].classList.toggle("played", k < nextBar);
  }
  lastBar = nextBar;

  const tail = t >= score.tail.start_s;
  let index = 0;
  while (index + 1 < score.blocks.length && t >= score.blocks[index + 1].at_s) index++;
  const block = score.blocks[index];
  const choice = tail ? score.blocks.length : index;
  if (selected !== choice) {
    if (selected !== -1) chapters.children[selected].removeAttribute("aria-current");
    chapters.children[choice].setAttribute("aria-current", "true");
    selected = choice;
    $("location").textContent = label(block);
    verses.dataset.passage = block.passage_id;
    verses.classList.toggle("doha", Boolean(block.number));
    verses.replaceChildren(...block.phrases.map(text => {
      const line = document.createElement("p");
      line.textContent = text;
      return line;
    }));
    lastPhrase = -1;
  }
  const phrase = tail ? -1 : block.phrases_s.filter(start => start <= t).length - 1;
  if (phrase !== lastPhrase) {
    Array.from(verses.children).forEach((line, i) => line.classList.toggle("singing", i === phrase));
    lastPhrase = phrase;
  }
  const next = score.blocks[index + 1];
  const note = audio.ended ? "Recording complete · Play again to restart" :
    tail ? (t >= score.tail.mangal_s ? "मंगल भवन" : "जयकार") + " · Holding दोहा १" :
    next ? "Up next · " + next.phrases[0] : "Up next · जयकार और मंगल भवन";
  if ($("note").textContent !== note) $("note").textContent = note;
}

function tick() {
  render();
  if (!audio.paused) animation = requestAnimationFrame(tick);
}

function seek(t) {
  if (!score) return;
  audio.currentTime = Math.max(0, Math.min(t, score.duration));
  render();
}

function toggle() {
  if (play.disabled) return;
  if (audio.paused) {
    if (audio.ended) seek(0);
    audio.play().catch(() => { $("note").textContent = "Playback paused. Press Play to resume."; });
  } else audio.pause();
}

function playbackState() {
  play.setAttribute("aria-label", audio.paused ? "Play recording" : "Pause recording");
  $("play-icon").setAttribute("d", audio.paused ? "M6 3L21 12L6 21Z" : "M5 4H10V20H5ZM14 4H19V20H14Z");
  cancelAnimationFrame(animation);
  tick();
}

async function openRecording() {
  const data = await api("/api/listen");
  const response = await fetch("/listen.wav", {cache: "no-store"});
  if (!response.ok) throw new Error("Could not read the recording.");
  const blob = await response.blob();
  const context = new OfflineAudioContext(1, 1, 16000);
  prepareWave(await context.decodeAudioData(await blob.arrayBuffer()));
  audio.src = URL.createObjectURL(blob);
  await new Promise((resolve, reject) => {
    audio.onloadedmetadata = resolve;
    audio.onerror = () => reject(new Error("This browser could not play the WAV file."));
  });
  score = data;
  for (const block of score.blocks) chapter(label(block), block.phrases[0], block.at_s);
  chapter("दोहा १ के बाद", "जयकार और मंगल भवन", score.tail.start_s);
  track.max = score.duration;
  $("total").textContent = $("length").textContent = clock(score.duration);
  for (const control of [play, $("back"), $("forward"), track]) control.disabled = false;
  render();
}

play.addEventListener("click", toggle);
$("back").addEventListener("click", () => seek(audio.currentTime - 5));
$("forward").addEventListener("click", () => seek(audio.currentTime + 5));
track.addEventListener("input", () => seek(Number(track.value)));
for (const event of ["play", "pause", "ended"]) audio.addEventListener(event, playbackState);
audio.addEventListener("seeked", render);
$("full").addEventListener("click", async () => {
  if (document.fullscreenElement) await document.exitFullscreen();
  else await document.documentElement.requestFullscreen();
});
document.addEventListener("fullscreenchange", () => {
  const text = document.fullscreenElement ? "Exit full screen" : "Full screen";
  $("full").querySelector("span").textContent = text;
  $("full").setAttribute("aria-label", text);
  $("full").title = text + " (F)";
});
document.addEventListener("keydown", event => {
  if (event.altKey || event.ctrlKey || event.metaKey || event.target.matches("input")) return;
  if (event.code === "Space") toggle();
  else if (event.key === "ArrowLeft") seek(audio.currentTime - 5);
  else if (event.key === "ArrowRight") seek(audio.currentTime + 5);
  else if (event.key.toLowerCase() === "f") $("full").click();
  else return;
  event.preventDefault();
});

openRecording().catch(error => { $("note").textContent = error.message; });
