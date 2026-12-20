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
// The most blocks on screen. Default 3 (previous, current, next). Open
// /tv?blocks=2 for current and next only, or ?blocks=5 for the earlier
// five-block layout. Fewer blocks gives larger print on a squarer screen.
const layouts = {
  2: ["current", "next"],
  3: ["previous", "current", "next"],
  5: ["earlier", "previous", "current", "next", "later"],
};
const slots = layouts[new URLSearchParams(location.search).get("blocks")] || layouts[3];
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
  if (displayed) render(displayed, false);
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

// Print size stays the same for every passage. It is the size at which the
// chosen number of usual two-line passages fill the screen, and never wider
// than the screen. A long passage (छंद, श्लोक: four printed lines) keeps that
// size; the blocks that no longer fit are left out for as long as it is on
// screen: the outer ones first, then previous, then next. Only a passage too
// tall for the screen on its own is shrunk, and then only that one.
const TYPICAL = 0.122;  // height / width of a usual two-line passage in the book
const priority = ["current", "next", "previous", "later", "earlier"];
const inside = { later: "next", earlier: "previous" };

function proportion(step) {
  const parts = step?.fragments || [];
  return parts.length ? parts.reduce((total, part) => total + part.height / part.width, 0) : TYPICAL;
}

function fitBook(state) {
  const frame = getComputedStyle(stage);
  const tracks = frame.gridTemplateRows.split(" ").length;
  const room = stage.clientHeight - parseFloat(frame.paddingTop) - parseFloat(frame.paddingBottom)
    - (tracks - 1) * parseFloat(frame.rowGap) - 2;
  const across = stage.clientWidth - parseFloat(frame.paddingLeft) - parseFloat(frame.paddingRight);
  let width = Math.max(0, Math.min(across, room / (TYPICAL * slots.length)));
  const chosen = new Set();
  let used = 0;
  for (const slot of priority) {
    const step = state[slot];
    if (!step || !slots.includes(slot)) continue;
    if (inside[slot] && !chosen.has(inside[slot])) continue;
    const height = proportion(step) * width;
    if (slot !== "current" && used + height > room) continue;
    chosen.add(slot);
    used += height;
  }
  if (used > room) width = Math.max(0, room / proportion(state.current));
  stage.style.setProperty("--book-width", `${width}px`);
  return slots.filter(slot => chosen.has(slot));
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

function render(state, animated = true) {
  const motion = animated && displayed && !interrupted && !reducedMotion.matches;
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
  const visible = fitBook(state);
  const nextReadings = new Map();
  for (const slot of visible) {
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
  bookBar.style.width = `${Math.round((state.book_progress || 0) * 1000) / 10}%`;
  try {
    follows(state.reading, state.current.step_id);
  } catch (error) {
    // The highlight is optional. Never let it stop the TV from following.
    console.error(error);
    unpaint();
  }
}

// ----- Live highlight of the sung words --------------------------------------
// The server sends how far the singers are through the current passage (0–1),
// how long ago that was heard, and their recent pace. Between updates, and when
// a few words are missed, the highlight keeps moving at that pace, for at most
// `hold_after` seconds past the last heard word. It never runs past the end of
// the passage and only moves back for a real repeat.

const bookBar = document.querySelector("#book-progress span");
const sungColor = { chaupai: "var(--sung-chaupai)", doha: "var(--sung-doha)" };
const REPEAT = 0.12;  // a drop larger than this is a repeated line, not jitter
let reading = null;
let shown = 0;
let painted = null;
let paintTimer = 0;

function follows(incoming, currentId) {
  if (!incoming || incoming.step_id !== currentId) {
    reading = null;
    unpaint();
    return;
  }
  if (reading?.step_id !== incoming.step_id) shown = 0;
  reading = { ...incoming, base: performance.now() / 1000 - incoming.age };
  paint();
}

function target(now) {
  let fraction = reading.fraction;
  if (!reading.paused && reading.pace) {
    const ahead = Math.min(now - reading.base, reading.hold_after);
    if (ahead > 0) fraction += reading.pace * ahead;
  }
  return Math.min(1, fraction);
}

function cutAt(marks, fraction) {
  // marks: [[progress, x], ...] in reading order along one printed line.
  if (fraction <= marks[0][0]) return 0;
  for (let i = 1; i < marks.length; i++) {
    const [p1, x1] = marks[i];
    if (fraction > p1) continue;
    const [p0, x0] = marks[i - 1];
    return p1 > p0 ? x0 + (x1 - x0) * (fraction - p0) / (p1 - p0) : x0;
  }
  return marks[marks.length - 1][1];
}

function currentRow(track, fraction) {
  // The last printed line whose first word the singers have reached.
  let row = 0;
  track.forEach((line, index) => { if (fraction >= line.marks[0][0] - 0.005) row = index; });
  return row;
}

function unpaint() {
  clearTimeout(paintTimer);
  paintTimer = 0;
  if (painted) {
    for (const name of ["backgroundImage", "backgroundSize", "backgroundPosition", "backgroundRepeat"]) {
      painted.style[name] = "";
    }
  }
  painted = null;
}

function paint() {
  clearTimeout(paintTimer);
  paintTimer = 0;
  const verse = reading && readings.get(reading.step_id);
  const inks = verse ? verse.querySelectorAll(".book-ink") : [];
  if (inks.length !== 1) {
    unpaint();
    return;
  }
  const ink = inks[0];
  if (painted !== ink) unpaint();
  painted = ink;
  const now = performance.now() / 1000;
  const want = target(now);
  shown = want < shown - REPEAT ? want : Math.max(shown, want);
  const color = sungColor[verse.dataset.group] || sungColor.chaupai;
  const images = [], sizes = [], positions = [];
  // Line mode: colour the whole line being sung (half a दोहा or चौपाई), not word by word.
  const lineMode = reading.style === "line";
  const singing = lineMode ? currentRow(reading.track, shown) : -1;
  reading.track.forEach((row, index) => {
    const x = lineMode ? (index === singing ? 100 : 0) : cutAt(row.marks, shown) / 10;
    const top = row.y[0] / 1000, height = (row.y[1] - row.y[0]) / 1000;
    images.push(`linear-gradient(to right, ${color} ${x}%, transparent ${x}%)`);
    sizes.push(`100% ${height * 100}%`);
    positions.push(`0 ${height < 1 ? top / (1 - height) * 100 : 0}%`);
  });
  ink.style.backgroundImage = images.join(", ");
  ink.style.backgroundSize = sizes.join(", ");
  ink.style.backgroundPosition = positions.join(", ");
  ink.style.backgroundRepeat = "no-repeat";
  // Keep moving at the singers' pace, about 15 times a second, only while needed.
  if (!reading.paused && reading.pace && shown < 1 && now - reading.base < reading.hold_after) {
    paintTimer = setTimeout(() => requestAnimationFrame(paint), 66);
  }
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
