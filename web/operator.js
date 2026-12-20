import { api, bindRecitalKeys, hindiNumber, moveRecital, pageLabel, passageCaption,
         readingBoundary, renderPassage, renderReadings } from "./shared.js";

const $ = id => document.getElementById(id);
const isPhone = location.pathname === "/phone";
const phoneKey = document.querySelector('meta[name="paath-control-key"]')?.content;
if (isPhone) {
  document.body.classList.add("phone");
  if (location.search) history.replaceState(null, "", "/phone");
}
else import("./phone-pairing.js");
const previous = $("previous");
const next = $("next");
const dohaButtons = { previous_doha: $("previous-doha"), next_doha: $("next-doha") };
const page = $("printed-page");
const passage = $("passage");
const jump = $("jump");
const error = $("error");
const connection = $("connection");
const kandSelect = $("quick-kand");
const numberInput = $("quick-number");
const verseSelect = $("quick-verse");
const goKand = $("go-kand");
const goVerse = $("go-verse");
let state;
let pages;
let kands;
let entries = [];
let entriesLoading = false;
let saving = false;
let reachable = false;
let updateCount = 0;
let pageRequest = 0;
let commandError = "";
let pageError = "";
let suggest;
if (!isPhone || phoneKey) {
  import("./suggest.js").then(module => {
    suggest = module.setupSuggest(step_id => send("jump", { step_id }), phoneKey);
    suggest.render(state?.suggest);
  }).catch(console.error);
}

function controls() {
  const offline = !reachable || !state;
  const unavailable = offline || saving;
  previous.disabled = offline || !state.previous;
  next.disabled = offline || !state.next;
  dohaButtons.previous_doha.disabled = unavailable || !state.previous || state.has_previous_doha === false;
  dohaButtons.next_doha.disabled = unavailable || !state.next || state.has_next_doha === false;
  page.disabled = offline || !pages;
  passage.disabled = unavailable || entriesLoading || entries.length === 0;
  jump.disabled = passage.disabled || !passage.value;
  kandSelect.disabled = unavailable || !kands;
  numberInput.disabled = kandSelect.disabled;
  verseSelect.disabled = kandSelect.disabled || !verseSelect.value;
  goKand.disabled = kandSelect.disabled || !kandSelect.value;
  goVerse.disabled = verseSelect.disabled;
  connection.dataset.status = reachable ? (state.tv_connected ? "online" : "waiting") : "offline";
  const message = reachable
    ? (state.tv_connected ? "TV connected" : "TV not connected")
    : (state ? (isPhone ? "Laptop disconnected" : "Local server disconnected") : "Connecting to Paath…");
  if (connection.textContent !== message) connection.textContent = message;
  error.textContent = commandError || pageError || state?.recovery_note || "";
  error.hidden = !error.textContent;
}

function applyState(incoming) {
  const oldState = state;
  state = incoming;
  reachable = true;
  if (oldState?.version !== state.version) {
    const notice = $("coverage-notice");
    notice.textContent = state.version;
    notice.title = state.coverage;
    notice.hidden = false;
  }
  if (oldState?.version !== state.version || oldState?.current.step_id !== state.current.step_id) {
    const { current } = state;
    $("operator-location").textContent = `${current.kand} · ${pageLabel(current)}`;
    $("operator-doha").textContent = current.form === "दोहा"
      ? ["दोहा", current.verse_number].filter(Boolean).join(" ")
      : state.upcoming_doha ? `आगामी दोहा ${state.upcoming_doha}` : "";
    renderReadings(state);
  }
  if (state.suggest) suggest?.render(state.suggest);
  const highlight = $("tv-highlight");
  if (highlight && typeof state.highlight === "boolean" && !highlightPending) {
    highlight.checked = state.highlight;
    highlight.disabled = false;
    const line = $("tv-line");
    if (line) {
      line.checked = state.highlight_style === "line";
      line.disabled = false;
    }
  }
  showStats(state.suggest?.stats);
  controls();
}

function showStats(stats) {
  // How much of the Paath the recogniser has followed since Paath started.
  const note = $("detection-stats");
  if (!note) return;
  if (!stats || !stats.lines) {
    note.hidden = true;
    return;
  }
  const moves = stats.moves || {};
  const sum = keys => keys.reduce((total, key) => total + (moves[key] || 0), 0);
  const since = new Date(stats.since * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const turns = stats.singer_changes || {};
  const singer = turns.reliable ? "in use" : (turns.recent_checked ? `checking (${turns.recent_hits}/${turns.recent_checked} right)` : "learning");
  const parts = [
    `Detected since ${since}: ${stats.lines_pct}% of lines (${stats.lines_detected}/${stats.lines}), ${stats.words_pct}% of words.`,
    `Moves: ${sum(["auto_words", "auto_estimate"])} on heard words, ${sum(["auto_pace", "auto_singer"])} on pace or singer change, ` +
      `${sum(["operator_next", "operator_jump"])} by operator, ${moves.operator_back || 0} corrected back.`,
    `Singer change: ${singer}.`,
  ];
  if (stats.training) parts.push(`Training clips saved: ${stats.training.clips} (${stats.training.megabytes} MB).`);
  const text = parts.join(" ");
  if (note.textContent !== text) note.textContent = text;
  note.hidden = false;
}

let highlightPending = false;
async function sendHighlight(box) {
  highlightPending = true;
  box.disabled = true;
  try {
    applyState(await api("/api/suggest", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(phoneKey ? { "X-Paath-Control-Key": phoneKey } : {}) },
      body: JSON.stringify({ action: "highlight", enabled: $("tv-highlight").checked,
                             style: $("tv-line")?.checked ? "line" : "words" }),
    }));
  } catch (failure) {
    box.checked = !box.checked;
    commandError = failure.message;
  } finally {
    highlightPending = false;
    box.disabled = false;
    controls();
  }
}
$("tv-highlight")?.addEventListener("change", event => sendHighlight(event.target));
$("tv-line")?.addEventListener("change", event => sendHighlight(event.target));

function showDestination() {
  const chosen = entries.find(entry => entry.current.step_id === passage.value);
  $("destination").hidden = !chosen;
  if (chosen) {
    const { current } = chosen;
    $("destination-location").textContent = `${current.kand} · ${passageCaption(current)}`;
    renderPassage($("destination-verse"), current);
    $("destination-before").textContent = chosen.previous ? passageCaption(chosen.previous) : readingBoundary.previous;
    $("destination-after").textContent = chosen.next ? passageCaption(chosen.next) : readingBoundary.next;
  }
  controls();
}

async function loadEntries() {
  const request = ++pageRequest;
  const selected = entries.find(entry => entry.current.step_id === passage.value)?.current;
  const samePage = selected?.printed_pages.includes(Number(page.value));
  entriesLoading = true;
  pageError = "";
  passage.replaceChildren(new Option("पाठ ढूँढ़ रहे हैं…", ""));
  showDestination();
  try {
    const results = await api(`/api/passages?page=${page.value}`);
    if (request !== pageRequest) return;
    entries = results;
    passage.replaceChildren(...entries.map(({ current }) => new Option(passageCaption(current), current.step_id)));
    const exact = entries.find(({ current }) =>
      current.step_id === (samePage ? selected.step_id : state.current.step_id));
    const destination = exact || entries[0];
    if (destination) passage.value = destination.current.step_id;
  } catch {
    if (request !== pageRequest) return;
    entries = [];
    passage.replaceChildren(new Option("पाठ उपलब्ध नहीं है", ""));
    pageError = "Could not load passages for this page.";
  } finally {
    if (request === pageRequest) {
      entriesLoading = false;
      showDestination();
    }
  }
}

function filterNumberedVerses() {
  const kand = kands.find(item => item.step_id === kandSelect.value);
  const query = numberInput.value.trim().replace(/[०-९]/g, digit => "०१२३४५६७८९".indexOf(digit));
  const match = query.match(/^(\d+)(?:\s*\(?\s*([क-हa-z])\s*\)?)?$/i);
  const variants = "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह";
  const letter = match?.[2]?.toLowerCase();
  const suffix = letter && (/^[a-z]$/.test(letter) ? variants[letter.charCodeAt(0) - 97] : letter);
  const found = kand?.verses.filter(verse => !query || (match && verse.number === Number(match[1])
    && (!suffix || verse.suffix === suffix))) || [];
  if (query) found.sort((a, b) => Number(b.form === "दोहा") - Number(a.form === "दोहा"));
  const selected = verseSelect.value;
  verseSelect.replaceChildren(...found.map(verse =>
    new Option(`${verse.form} ${verse.label} · पृष्ठ ${hindiNumber(verse.page)}`, verse.step_id)));
  if (found.some(verse => verse.step_id === selected)) verseSelect.value = selected;
  if (!found.length) verseSelect.add(new Option("कोई पद नहीं मिला", ""));
  controls();
}

async function poll() {
  const count = updateCount;
  try {
    if (!saving) {
      const incoming = await api(isPhone ? "/api/state?live=1" : "/api/state");
      if (count === updateCount && !saving) applyState(incoming);
      if (state && !pages) {
        pages = await api("/api/pages");
        page.replaceChildren(...pages.map(number => new Option(hindiNumber(number), number)));
        page.value = state.current.printed_pages[0];
        loadEntries();
      } else if (!saving && pageError && !entriesLoading) {
        loadEntries();
      }
      if (state && !kands) {
        kands = await api("/api/quick-jump");
        kandSelect.replaceChildren(...kands.map(item => new Option(item.name, item.step_id)));
        kandSelect.value = kands.find(item => item.name === state.current.kand)?.step_id || kands[0].step_id;
        filterNumberedVerses();
      }
    }
  } catch (failure) {
    if (isPhone && failure.status === 401) location.reload();
    if (count === updateCount && !saving) {
      reachable = false;
      suggest?.render();
      controls();
    }
  } finally {
    setTimeout(poll, state?.suggest?.active ? 150 : 650);
  }
}

async function send(action, fields = {}) {
  if (saving || !reachable) return;
  saving = true;
  updateCount++;
  commandError = "";
  suggest?.clearProposal();
  controls();
  try {
    const incoming = await moveRecital(action, fields, state, phoneKey);
    applyState(incoming);
  } catch (failure) {
    if (isPhone && failure.status === 401) location.reload();
    commandError = failure.message;
  } finally {
    saving = false;
    controls();
  }
}

previous.addEventListener("click", () => send("previous"));
next.addEventListener("click", () => send("next", { from_step_id: state?.current.step_id }));
page.addEventListener("change", loadEntries);
passage.addEventListener("change", showDestination);
kandSelect.addEventListener("change", () => {
  numberInput.value = "";
  filterNumberedVerses();
});
numberInput.addEventListener("input", filterNumberedVerses);
goKand.addEventListener("click", () => send("jump", { step_id: kandSelect.value }));
$("quick-form").addEventListener("submit", event => {
  event.preventDefault();
  if (!goVerse.disabled) send("jump", { step_id: verseSelect.value });
});
$("jump-form").addEventListener("submit", event => {
  event.preventDefault();
  if (!jump.disabled) send("jump", { step_id: passage.value });
});

for (const [action, button] of Object.entries(dohaButtons)) {
  button.addEventListener("click", () => send(action, { from_step_id: state?.current.step_id }));
}
bindRecitalKeys(action => {
  if (action === "previous") previous.click();
  else if (action === "next") next.click();
  else dohaButtons[action].click();
});

$("open-tv").addEventListener("click", event => {
  if (event.ctrlKey || event.shiftKey || event.altKey || event.metaKey) return;
  const display = window.open("/tv", "paath-tv", "popup,width=1152,height=648,resizable=yes");
  if (display) {
    display.focus();
    event.preventDefault();
  }
});

poll();
