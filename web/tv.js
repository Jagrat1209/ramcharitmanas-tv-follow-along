import { api, bindRecitalKeys, moveRecital, renderPassage } from "./shared.js";

const stage = document.querySelector(".tv-readings");
const location = document.querySelector(".tv-location");
const kand = document.querySelector(".tv-kand");
const doha = document.querySelector(".tv-doha");
const light = document.getElementById("tracking-light");
const labels = {confirmed:"पाठ मिल रहा है",estimated:"समय के अनुमान से आगे",lost:"पाठ नहीं मिल रहा है"};

function signal(value) {
  if (light.dataset.state === (value || "")) return;
  light.hidden = !labels[value];
  light.dataset.state = value || "";
  light.setAttribute("aria-label",labels[value] || "");
}
const slots = ["earlier", "previous", "current", "next", "later"];
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const edgeTravel = 24;
let animations = [];
let readings = new Map();
let displayed;
let interrupted = false;
let moving = false;
let moveCount = 0;

document.body.addEventListener("dblclick", () => {
  const change = document.fullscreenElement
    ? document.exitFullscreen()
    : document.documentElement.requestFullscreen();
  change.catch(() => {}); // Browser fullscreen is also available through F11.
});

function cancelMotion() {
  for (const animation of animations) animation.cancel();
  animations = [];
  for (const verse of stage.querySelectorAll(".departing")) verse.remove();
}

reducedMotion.addEventListener("change", cancelMotion);
window.addEventListener("resize", () => {
  cancelMotion();
  if (displayed) fitBook(displayed);
});

function moveDirection(state) {
  if (!displayed) return 0;
  if (displayed.next?.step_id === state.current.step_id) return 1;
  if (displayed.previous?.step_id === state.current.step_id) return -1;
  return 0;
}

function animate(verse, fromY, fromOpacity, toY, toOpacity) {
  // Bring the new verse into focus before its vertical motion finishes.
  const motion = verse.animate([
    { transform: `translate3d(0, ${fromY}px, 0)`, opacity: fromOpacity },
    { opacity: toOpacity, offset: 0.64 },
    { transform: `translate3d(0, ${toY}px, 0)`, opacity: toOpacity },
  ], { duration: 145, easing: "cubic-bezier(0.22, 0.62, 0.35, 1)" });
  animations.push(motion);
  return motion;
}

function enter(step) {
  const verse = document.createElement("p");
  verse.className = "verse tv-verse";
  verse.dataset.step = step.step_id;
  renderPassage(verse, step);
  return verse;
}

function fitBook(state) {
  // Use one width for every block so the PDF's punctuation columns stay aligned.
  const frame = getComputedStyle(stage);
  const budget = stage.clientHeight - parseFloat(frame.paddingTop) - parseFloat(frame.paddingBottom)
    - (slots.length - 1) * parseFloat(frame.rowGap) - 2;
  const proportion = slots.reduce((sum, slot) =>
    sum + (state[slot]?.fragments || []).reduce((total, part) => total + part.height / part.width, 0), 0);
  stage.style.setProperty("--book-width", `${Math.max(0, budget / (proportion || 1))}px`);
}

function edgeOffset(rect, direction) {
  const room = direction > 0 ? window.innerHeight - rect.bottom : rect.top;
  return direction * Math.min(edgeTravel, Math.max(0, room - 4));
}

function transition(nextReadings, positions, direction) {
  const moves = [];
  for (const [id, verse] of nextReadings) {
    const old = positions.get(id);
    const rect = verse.getBoundingClientRect();
    const offset = old ? old.rect.top - rect.top : edgeOffset(rect, direction);
    const opacity = getComputedStyle(verse).opacity;
    moves.push([verse, direction ? offset : 0, old?.opacity ?? 0, 0, opacity]);
  }
  for (const move of moves) animate(...move);
  if (!direction) return;
  for (const [id, old] of positions) {
    if (nextReadings.has(id)) continue;
    const verse = readings.get(id);
    verse.classList.add("departing");
    verse.setAttribute("aria-hidden", "true");
    Object.assign(verse.style, {
      top: `${old.rect.top}px`,
      left: `${old.rect.left}px`,
      width: `${old.rect.width}px`,
    });
    stage.append(verse);
    animate(verse, 0, old.opacity, edgeOffset(old.rect, -direction), 0).onfinish = () => verse.remove();
  }
}

function render(state) {
  const motion = displayed && !interrupted && !reducedMotion.matches;
  const positions = new Map();
  if (motion) {
    // Measure the on-screen position, including any unfinished movement.
    for (const [id, verse] of readings) {
      positions.set(id, { rect: verse.getBoundingClientRect(), opacity: getComputedStyle(verse).opacity });
    }
  }
  cancelMotion();
  kand.textContent = state.current.kand;
  if (state.current.form === "दोहा") {
    doha.textContent = ["दोहा", state.current.verse_number].filter(Boolean).join(" ");
  } else {
    doha.textContent = state.upcoming_doha ? `आगामी दोहा ${state.upcoming_doha}` : "";
  }
  location.hidden = false;
  fitBook(state);
  const nextReadings = new Map();
  for (const slot of slots) {
    const step = state[slot];
    if (!step) continue;
    const verse = readings.get(step.step_id) ?? enter(step);
    verse.dataset.slot = slot;
    if (slot === "current") verse.setAttribute("aria-current", "true");
    else verse.removeAttribute("aria-current");
    nextReadings.set(step.step_id, verse);
  }
  stage.replaceChildren(...nextReadings.values());
  if (motion) transition(nextReadings, positions, moveDirection(state));
  readings = nextReadings;
  displayed = state;
}

function showPosition(state) {
  signal(state.tracking_light);
  if (displayed?.version !== state.version || displayed.current.step_id !== state.current.step_id) render(state);
  displayed = state;
  interrupted = false;
}

bindRecitalKeys(async action => {
  if (moving || !displayed || interrupted) return;
  if ((action === "previous" && !displayed.previous) || (action === "next" && !displayed.next)) return;
  moving = true;
  moveCount++;
  try {
    showPosition(await moveRecital(action, { from_step_id: displayed.current.step_id }, displayed));
  } catch {
    interrupted = true;
    signal("lost");
  } finally {
    moving = false;
  }
});

async function follow() {
  const count = moveCount;
  let retry = 350;
  try {
    const after = displayed?.cursor;
    const state = await api(after ? `/api/tv?after=${encodeURIComponent(after)}` : "/api/tv");
    if (!moving && count === moveCount) showPosition(state);
    if (state.cursor) retry = moving ? 20 : 0;
  } catch {
    if (!moving && count === moveCount) {
      interrupted = true;
      signal("lost");
    }
  } finally {
    setTimeout(follow, retry);
  }
}

// Backup to the server's keep-awake: ask the browser to keep this screen on.
// The browser releases the lock whenever the tab is hidden, so take it again
// each time the TV page becomes visible.
async function holdScreen() {
  if (!navigator.wakeLock || document.visibilityState !== "visible") return;
  try {
    await navigator.wakeLock.request("screen");
  } catch {
    // Unsupported or refused (e.g. battery saver). The server request still applies.
  }
}
document.addEventListener("visibilitychange", holdScreen);
holdScreen();

follow();
