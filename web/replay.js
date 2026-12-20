import { api, passageCaption } from "./shared.js";
import { audioFor, command, digest, download, prepareAudio, renderReport, trackJob, upload } from "./library.js";
import { setupTimeline, timestamp } from "./timeline.js";

const $ = id => document.getElementById(id);
const playback = $("playback");
const fileInput = $("recording");
const starting = $("starting");
const status = $("marker-status");
let marks = [], intervals = [], steps = [], takes = [], selected, result, openInterval;
let clip, url, audioHash, audioName = "reader", uploaded = false;
let dirty = false, busy = false, library = false, activeJob;
let comparison;
let reports = [];
const seconds = time => Number(time.toFixed(3));
const timeline = setupTimeline(playback, seek, () => ({marks, intervals}));
const markerCaption = step => passageCaption(step) + (step.audio_supported ? "" : " · Manual only");
const nextStep = () => {
  const first = Number(starting.value);
  const next = steps[first + marks.length];
  return next?.order === steps[first]?.order + marks.length ? next : undefined;
};
const ready = () => clip && playback.readyState >= 1 && !playback.error && Number.isFinite(playback.duration);
const evaluation = () => $("split").value === "evaluation";
const assisted = () => marks.some(mark => mark.source === "draft");

function announce(text = "", failure = false) {
  $("message").textContent = text;
  $("message").hidden = !text;
  $("message").classList.toggle("failure", failure);
  if (text) $("message").scrollIntoView({block:"nearest"});
}

async function task(work) {
  if (busy) return;
  busy = true;
  controls();
  announce();
  try { await work(); }
  catch (error) { announce(error.message || "The local rehearsal could not finish.", true); }
  finally { busy = false; controls(); }
}

function controls() {
  const upcoming = nextStep();
  const usable = !busy && ready();
  const canSave = usable && audioHash && marks.length && $("reader").value.trim() && !openInterval;
  fileInput.disabled = busy;
  $("first-doha").disabled = busy;
  $("reader").disabled = busy;
  $("split").disabled = busy || uploaded || assisted();
  $("confirm-label").hidden = !evaluation();
  $("confirm").disabled = busy;
  $("role-hint").textContent = !library ? "" : evaluation()
    ? "Reserve a different take for evaluation. Tap its marks yourself. Saving fixes the role for this audio."
    : "Tuning allows estimated starts. Saving keeps this audio in the tuning set.";
  starting.disabled = busy || !steps.length || marks.length > 0;
  $("find-start").hidden = marks.length > 0;
  $("find-start").disabled = starting.disabled;
  if (starting.disabled) $("matches").hidden = true;
  $("mark").disabled = !usable || !upcoming;
  $("undo").disabled = busy || !marks.length;
  $("interval").disabled = !usable;
  $("interval").textContent = openInterval ? "Mark interval end" : "Mark interval start";
  $("interval-kind").disabled = busy || Boolean(openInterval);
  $("cancel-interval").hidden = !openInterval;
  $("undo-interval").disabled = busy || !intervals.length;
  $("export").disabled = !canSave;
  $("save").disabled = !canSave || (evaluation() && !$("confirm").checked);
  $("test").disabled = $("save").disabled || (marks.length === 1 && !intervals.length);
  $("replay-mode").disabled = busy;
  $("replay-fallback").disabled = busy;
  $("report-list").disabled = busy;
  $("draft").disabled = !canSave || marks.length !== 1 || !steps[Number(starting.value)]?.audio_supported;
  $("draft-panel").hidden = !library || evaluation();
  $("open-saved").disabled = busy || !$("saved").value;
  $("new-take").disabled = busy;
  $("saved").disabled = busy;
  for (const b of $("marks").querySelectorAll(".adjust button")) b.disabled = busy;
  $("mark-preview").textContent = upcoming
    ? [markerCaption(upcoming), ...(upcoming.lines || [])].join("\n")
    : (steps.length ? "इस अंश का अंत" : "");
}

function edit() {
  dirty = true;
  selected = result = undefined;
  reports = [];
  $("results").hidden = true;
  $("confirm").checked = false;
  $("message").hidden = true;
}

function seek(t) {
  if (!ready()) return;
  playback.pause();
  playback.currentTime = Math.max(0, Math.min(playback.duration, t));
}

function button(text, handler, title = text) {
  const control = document.createElement("button");
  control.type = "button";
  control.className = "button";
  control.textContent = text;
  control.setAttribute("aria-label", title);
  control.addEventListener("click", handler);
  return control;
}

function changeTime(index, amount) {
  const at = seconds(marks[index].at_s + amount);
  if (at < 0 || at >= playback.duration || (index && at <= marks[index-1].at_s) ||
      (marks[index+1] && at >= marks[index+1].at_s)) return;
  marks[index].at_s = at;
  edit();
  draw();
  seek(at - 1);
  $("marks").children[index].querySelectorAll(".adjust button")[amount < 0 ? 0 : 1].focus();
}

function draw() {
  timeline.draw();
  $("mark-count").textContent = marks.length + (marks.length === 1 ? " mark" : " marks");
  $("no-marks").hidden = Boolean(marks.length);
  $("marks").replaceChildren(...marks.map((mark, index) => {
    const step = steps.find(step => step.id === mark.passage_id);
    const item = document.createElement("li");
    const point = button(timestamp(mark.at_s), () => seek(mark.at_s - 1));
    point.classList.add("point");
    const name = document.createElement("div");
    const meta = document.createElement("small");
    meta.textContent = markerCaption(step) + (mark.source === "draft" ? " · Estimate" : "");
    name.className = "label";
    name.lang = "hi";
    name.append(step.lines?.[0] || step.id, meta);
    const adjust = document.createElement("div");
    adjust.className = "adjust";
    adjust.append(button("−", () => changeTime(index, -0.1), "Earlier by 0.1 seconds"),
                  button("+", () => changeTime(index, 0.1), "Later by 0.1 seconds"));
    item.append(point, name, adjust);
    return item;
  }));
  $("intervals").replaceChildren(...intervals.map(interval => {
    const li = document.createElement("li");
    li.append(button(timestamp(interval.start_s), () => seek(interval.start_s)),
              interval.kind + " to " + timestamp(interval.end_s));
    return li;
  }));
  controls();
}

function clearClip() {
  timeline.clear();
  playback.pause();
  if (url) URL.revokeObjectURL(url);
  playback.removeAttribute("src");
  playback.load();
  clip = url = audioHash = selected = result = openInterval = undefined;
  reports = [];
  uploaded = dirty = false;
  marks = [];
  intervals = [];
  $("reader").value = "";
  $("confirm").checked = false;
  $("split").value = "tuning";
  $("speed").value = "1";
  $("results").hidden = true;
  $("download-audio").hidden = true;
  $("filename").textContent = "";
  $("find-start").value = "";
  $("matches").hidden = true;
  starting.value = String(steps.findIndex(step => step.audio_supported));
  status.textContent = "Play the clip and tap M when each block begins.";
  draw();
}

function setClip(blob, key, filename, converted) {
  clearClip();
  clip = blob;
  audioHash = key;
  audioName = filename.replace(/\.[^.]+$/, "");
  url = URL.createObjectURL(blob);
  playback.src = url;
  timeline.load(blob);
  $("filename").textContent = filename + " · mono, 16 kHz";
  $("download-audio").hidden = !converted;
  $("download-audio").href = url;
  $("download-audio").download = audioName + ".wav";
}

function mayReplace() {
  return !dirty || window.confirm("Open another recording and discard unsaved changes?");
}

function mark() {
  if ($("mark").disabled) return;
  const at_s = seconds(playback.currentTime);
  if (at_s >= playback.duration || (marks.length && at_s <= marks[marks.length - 1].at_s)) {
    status.textContent = "Move to a later time or undo the last mark.";
    return;
  }
  marks.push({at_s, passage_id: nextStep().id});
  edit();
  status.textContent = "Marked at " + timestamp(at_s) + ".";
  draw();
  $("marks").scrollTop = $("marks").scrollHeight;
}

function markInterval() {
  const at = Math.min(seconds(playback.currentTime), playback.duration);
  if (!openInterval) {
    openInterval = {kind: $("interval-kind").value, start_s: at};
    status.textContent = "Mark the end when the reader resumes.";
  } else if (at > openInterval.start_s) {
    intervals.push({...openInterval, end_s: at});
    openInterval = undefined;
    status.textContent = "Interval marked.";
  } else {
    status.textContent = "Mark the end after the start.";
    return;
  }
  edit();
  draw();
}

function metadata() {
  return {schema: 1, reader: $("reader").value.trim(), audio_sha256: audioHash, marks, intervals,
          split: $("split").value, confirmed: $("confirm").checked, source: assisted() ? "draft" : "manual"};
}

async function refresh() {
  const data = await api("/api/rehearsals", {timeout:15000});
  for (const option of $("replay-mode").querySelectorAll('[value^="whisper-"]')) {
    option.disabled = !data.models?.includes(option.value);
    if (option.disabled && !option.textContent.includes("not installed")) option.textContent += " · not installed";
  }
  library = data.enabled;
  $("first-doha").hidden = !library || !data.first_doha;
  takes = data.takes;
  $("launch-help").hidden = library;
  $("comparison").hidden = !takes.length;
  for (const id of ["saved-panel","save","test-panel","split-label"]) $(id).hidden = !library;
  $("saved").replaceChildren(new Option(takes.length ? "Choose a take or revision" : "No saved recordings yet", ""),
    ...takes.map(t => new Option(t.reader + " · " + t.split + " · " + t.count + " starts · " +
      new Date(t.created).toLocaleString(), t.revision)));
  if (selected) $("saved").value = selected.revision;
  if ($("comparison").open) await compare();
  controls();
}

async function compare() {
  if (!library) return;
  comparison = await api("/api/rehearsals/results");
  const label = key => key === "evaluation" ? "Independent evaluation" : "Tuning";
  const timing = r => r ? r.within_2s + "/" + r.transitions + " within two seconds · " +
    r.late + " late · " + r.never_proposed_in_transition + " missed · " +
    r.false_advances + " false" : "Awaiting a timed replay";
  $("scoreboard").replaceChildren(...Object.entries(comparison.groups).map(([key, metrics]) => {
    const panel = document.createElement("section");
    const heading = document.createElement("h3");
    heading.textContent = label(key);
    panel.append(heading, timing(metrics));
    if (metrics) {
      const detail = document.createElement("p");
      const rate = metrics.within_2s_percent;
      detail.textContent = (rate == null ? "Hold checks only" : rate + "% on time") +
        (metrics.delay_s_median == null ? "" : " · Median " + metrics.delay_s_median + " s · 95th percentile " + metrics.delay_s_p95 + " s");
      panel.append(detail);
      const coverage = document.createElement("p");
      coverage.textContent = metrics.covered_pairs + " of " + metrics.eligible_pairs +
        " different passage changes tested · " + metrics.pending_takes + " takes awaiting tests";
      panel.append(coverage);
      if (metrics.benchmark) {
        const grade = document.createElement("strong");
        grade.textContent = metrics.benchmark === "go" ? "Target met on the tested takes only" :
          "Rehearsal benchmark · " + metrics.benchmark;
        panel.append(grade);
      }
    }
    return panel;
  }));
  $("overlap").textContent = comparison.shared_readers.length
    ? "The same reader label appears in both sets. Check independence for " + comparison.shared_readers.join(", ") + "."
    : "The target is 95% within two seconds with no false suggestions. Check actual pauses and repeats too.";
  $("score-rows").replaceChildren(...comparison.rows.map(row => {
    const description = row.reader + " · " + label(row.split) + " · " + new Date(row.created).toLocaleString();
    return button(description + " · " + timing(row.report), () => {
      if (!busy && mayReplace()) task(() => openSaved(row));
    });
  }));
}

async function save() {
  if (selected && !dirty) return selected;
  if (!uploaded) await upload(clip, audioHash);
  selected = await command("save", {key: audioHash, data: metadata()});
  uploaded = true;
  dirty = false;
  await refresh();
  return selected;
}

function showResults(data) {
  result = data;
  renderReport(data, marks, steps, at => seek(at-1));
}

function listReports(items) {
  reports = items;
  $("report-picker").hidden = items.length < 2;
  $("report-list").replaceChildren(...items.map((run,i) => new Option(
    run.version + " · " + run.report.within_2s + "/" + run.report.transitions + " within 2 s · " +
    run.report.false_advances + " false · " + new Date(run.finished).toLocaleString(),i)));
  if (items.length) showResults(items[0]);
}
$("report-list").addEventListener("change", () => showResults(reports[Number($("report-list").value)]));

async function openSaved(take) {
  const ref = {key: take.key, revision: take.revision};
  const [blob, info] = await Promise.all([audioFor(ref.key), command("open", ref)]);
  const data = info.data;
  if (data.audio_sha256 !== ref.key) throw new Error("The saved marks do not match this recording.");
  fileInput.value = "";
  setClip(blob, ref.key, data.reader + ".wav", true);
  selected = ref;
  uploaded = true;
  $("reader").value = data.reader;
  $("split").value = data.split;
  $("confirm").checked = data.confirmed;
  marks = data.marks;
  intervals = data.intervals;
  starting.value = String(steps.findIndex(step => step.id === marks[0].passage_id));
  $("saved").value = ref.revision;
  draw();
  listReports(info.reports);
}

async function openFirstDoha() {
  const [response, score] = await Promise.all([fetch("/listen.wav", {cache:"no-store"}), api("/api/listen")]);
  if (!response.ok) throw new Error("The first recording is unavailable. Choose your own file.");
  const blob = await response.blob();
  setClip(blob, await digest(blob), "first-doha.wav", false);
  fileInput.value = "";
  $("saved").value = "";
  $("reader").value = score.reader;
  marks = score.blocks.map(({passage_id, at_s}) => ({passage_id, at_s, source:"draft"}));
  intervals = [score.tail];
  starting.value = String(steps.findIndex(step => step.id === marks[0].passage_id));
  status.textContent = "The original five estimates are loaded. Use Run timed replay to test the recognizer.";
  draw();
  $("test-panel").scrollIntoView({block:"nearest"});
}

async function watch(job) {
  activeJob = job;
  const draft = job.action === "draft";
  $("job").hidden = false;
  $("cancel-job").disabled = false;
  $("job-title").textContent = draft ? "Estimating passage starts" : "Running timed replay";
  $("job-detail").textContent = "Loading the local Hindi model…";
  $("job-progress").value = 0;
  $("job").scrollIntoView({block:"nearest"});
  try {
    const data = await trackJob(job.id, state => {
      $("job-progress").value = state.fraction;
      $("job-detail").textContent = Math.floor(state.fraction*100) + "% · " +
        (state.status === "stopping" ? "Stopping after this window…" : "The TV and microphone are untouched.");
    });
    if (!data) return announce("Test cancelled. The saved take is still available.");
    if (draft) {
      if (data.marks.length <= 1) return announce("No reliable next start found. Continue by tapping M.");
      marks = data.marks;
      edit();
      draw();
      announce("Added " + (marks.length - 1) + " estimated starts. Check them by ear and save the corrected version.");
    } else {
      listReports([data,...reports]);
      if ($("comparison").open) await compare();
      $("results").scrollIntoView({block:"nearest"});
    }
  } finally {
    $("job").hidden = true;
    activeJob = undefined;
  }
}

async function launch(action) {
  playback.pause();
  const ref = await save();
  await watch(await command(action, {...ref,prediction:$("replay-mode").value,
    timed_fallback:action==="score" && !$("replay-timing").hidden && $("replay-fallback").checked}));
}

$("replay-mode").addEventListener("change", () => {
  $("replay-timing").hidden = !["safe","balanced","aggressive","very_aggressive"].includes($("replay-mode").value);
});

fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  if (!file || !mayReplace()) { fileInput.value = ""; return; }
  task(async () => {
    const wav = await prepareAudio(file);
    setClip(wav, await digest(wav), file.name, wav !== file);
    $("saved").value = "";
    status.textContent = "Tap M when each block starts, including any manual-only passages.";
  });
});
playback.addEventListener("loadedmetadata", controls);
playback.addEventListener("error", () => { status.textContent = "The audio could not be played. Try a PCM WAV."; controls(); });
starting.addEventListener("change", controls);
$("comparison").addEventListener("toggle", () => {
  if ($("comparison").open) compare().catch(err => announce(err.message, true));
});
$("export-comparison").addEventListener("click", async () => {
  try { await compare(); download("rehearsal-comparison.json", comparison); }
  catch (err) { announce(err.message, true); }
});
$("find-start").addEventListener("input", () => {
  const normal = text => text.normalize("NFC").replace(/[०-९]/g, d => String("०१२३४५६७८९".indexOf(d)))
    .replace(/[ँं]/g, "ं").replace(/\s/g, "");
  const query = normal($("find-start").value);
  const list = $("matches");
  list.hidden = !query;
  if (list.hidden) return;
  const rows = [];
  steps.forEach((step, i) => {
    const line = step.lines?.find(text => normal(text).includes(query));
    if (!line && !step.printed_pages.some(page => String(page) === query)) return;
    const choice = button(markerCaption(step) + " · " + (line || step.lines?.[0] || step.id), () => {
      if (starting.disabled) return;
      starting.value = String(i);
      list.hidden = true;
      $("find-start").value = "";
      controls();
    });
    choice.lang = "hi";
    rows.push(choice);
  });
  list.replaceChildren(...rows);
  if (!rows.length) list.textContent = "No match in the indexed audio ranges.";
});
$("reader").addEventListener("input", () => { if (marks.length) edit(); controls(); });
$("split").addEventListener("change", () => { if (marks.length) edit(); controls(); });
$("confirm").addEventListener("change", controls);
$("mark").addEventListener("click", mark);
$("undo").addEventListener("click", () => { marks.pop(); edit(); draw(); status.textContent = "Last mark removed."; });
$("interval").addEventListener("click", markInterval);
$("cancel-interval").addEventListener("click", () => { openInterval = undefined; controls(); });
$("undo-interval").addEventListener("click", () => { intervals.pop(); edit(); draw(); });
$("speed").addEventListener("change", () => { playback.playbackRate = Number($("speed").value); });
$("back-3").addEventListener("click", () => seek(playback.currentTime - 3));
$("forward-3").addEventListener("click", () => seek(playback.currentTime + 3));
$("export").addEventListener("click", () => {
  download(audioName + ".marks.json", metadata());
  dirty = false;
  status.textContent = "Exported marks. Keep the matching WAV and JSON together.";
});
$("download-results").addEventListener("click", () => download(audioName + ".results.json", {...metadata(), ...result}));
$("saved").addEventListener("change", controls);
$("first-doha").addEventListener("click", () => {
  if (mayReplace()) task(openFirstDoha);
});
$("new-take").addEventListener("click", () => {
  if (mayReplace()) { clearClip(); fileInput.value = ""; $("saved").value = ""; announce(); }
});
$("open-saved").addEventListener("click", () => {
  const take = takes.find(t => t.revision === $("saved").value);
  if (take && mayReplace()) task(() => openSaved(take));
});
$("save").addEventListener("click", () => task(async () => { await save(); announce("Saved locally in rehearsal/takes. Earlier versions are preserved."); }));
$("draft").addEventListener("click", () => task(() => launch("draft")));
$("test").addEventListener("click", () => task(() => launch("score")));
$("cancel-job").addEventListener("click", async () => {
  if (!activeJob) return;
  $("cancel-job").disabled = true;
  try { await command("cancel", {id: activeJob.id}); }
  catch (err) { announce(err.message, true); $("cancel-job").disabled = false; }
});
document.addEventListener("keydown", event => {
  if (event.key.toLowerCase() !== "m" || event.repeat || event.ctrlKey || event.altKey || event.metaKey ||
      event.target.closest("input, textarea, select, [contenteditable]")) return;
  event.preventDefault();
  mark();
});
window.addEventListener("beforeunload", event => {
  if (dirty) { event.preventDefault(); event.returnValue = ""; }
});

await task(async () => {
  steps = await api("/api/replay/passages", {timeout:15000});
  starting.replaceChildren(...steps.map((step, i) =>
    new Option(markerCaption(step) + " · " + (step.lines?.[0] || step.id), i)));
  clearClip();
  await refresh();
  if (library) {
    const job = await api("/api/rehearsals/job");
    if (["running", "stopping"].includes(job.status)) { await openSaved(job); await watch(job); }
  }
});
