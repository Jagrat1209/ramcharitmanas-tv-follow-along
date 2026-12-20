import { api } from "./shared.js";

const MAX_BYTES = 64 * 1024 * 1024;
const RATE = 16000;

export async function digest(blob) {
  const hash = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  return Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2,"0")).join("");
}

function writeText(view, offset, s) {
  for (let i = 0; i < s.length; i++) view.setUint8(offset + i, s.charCodeAt(i));
}

function isMonoPcm(buffer) {
  const info = new DataView(buffer);
  if (info.byteLength < 44 || info.getUint32(0) !== 0x52494646 || info.getUint32(8) !== 0x57415645) return false;
  let p = 12;
  while (p + 24 <= info.byteLength) {
    if (info.getUint32(p) === 0x666d7420) {
      return info.getUint16(p+8, true) === 1 && info.getUint16(p+10, true) === 1 &&
             info.getUint32(p+12, true) === RATE && info.getUint16(p+22, true) === 16;
    }
    const len = info.getUint32(p+4, true);
    p += 8 + len + (len % 2);
  }
  return false;
}

// Decode locally. Discard the video track, mix channels to mono and export the
// exact PCM data used for playback, marking and testing. Keep compatible WAVs intact.
export async function prepareAudio(file) {
  if (file.size > 192 * 1024 * 1024) throw new Error("Choose a shorter clip or extract the audio track first.");
  const buffer = await file.arrayBuffer();
  const tooLong = "Choose a recording of 34 minutes or less.";
  if (isMonoPcm(buffer)) {
    if (file.size > MAX_BYTES) throw new Error(tooLong);
    return file;
  }
  const offline = new OfflineAudioContext(1, 1, RATE);
  let decoded;
  try {
    decoded = await offline.decodeAudioData(buffer);
  } catch {
    throw new Error("This browser could not decode the clip. Try Edge or choose a PCM WAV.");
  }
  const bytes = 44 + decoded.length * 2;
  if (bytes > MAX_BYTES) throw new Error(tooLong);
  const out = new DataView(new ArrayBuffer(bytes));
  writeText(out, 0, "RIFF");
  out.setUint32(4, bytes - 8, true);
  writeText(out, 8, "WAVEfmt ");
  out.setUint32(16, 16, true);
  out.setUint16(20, 1, true);
  out.setUint16(22, 1, true);
  out.setUint32(24, RATE, true);
  out.setUint32(28, 2 * RATE, true);
  out.setUint16(32, 2, true);
  out.setUint16(34, 16, true);
  writeText(out, 36, "data");
  out.setUint32(40, bytes - 44, true);
  const tracks = Array.from({length: decoded.numberOfChannels}, (_, i) => decoded.getChannelData(i));
  for (let i = 0; i < decoded.length; i++) {
    let sample = 0;
    for (const track of tracks) sample += track[i];
    out.setInt16(44 + 2*i, Math.min(32767, Math.max(-32768, Math.round(sample * 32768 / tracks.length))), true);
  }
  return new Blob([out], {type: "audio/wav"});
}

export function download(name, data) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2) + "\n"], { type: "application/json" }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export async function upload(blob, key) {
  const response = await fetch("/api/rehearsals/audio", {
    method: "POST", headers: { "Content-Type": "audio/wav" }, body: blob
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Could not save the audio.");
  if (key !== data.key) throw new Error("The saved recording does not match the selected file.");
}

export async function audioFor(key) {
  const response = await fetch("/api/rehearsals/audio?key=" + encodeURIComponent(key), {cache: "no-store"});
  if (!response.ok) throw new Error("Could not open the audio for this take.");
  const wav = await response.blob();
  if (await digest(wav) !== key) throw new Error("The saved recording changed. Use the original clip.");
  return wav;
}

export function command(action, params = {}) {
  return api("/api/rehearsals", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, ...params }), timeout: 30000
  });
}

export async function trackJob(id, update) {
  while (true) {
    const job = await api("/api/rehearsals/job", { timeout: 15000 });
    if (job.id !== id) throw new Error("A newer test started. Open your saved take to see the last completed result.");
    update(job);
    if (job.status === "finished") return job.result;
    if (job.status === "cancelled") return null;
    if (job.status === "failed") throw new Error(job.error);
    await new Promise(resolve => setTimeout(resolve, 500));
  }
}

export function renderReport(result, marks, steps, seek) {
  const $ = id => document.getElementById(id);
  const r = result.report;
  $("results").hidden = false;
  const label = result.split === "tuning" ? "Tuning only" : "Independent evaluation";
  $("report-label").textContent = label + " · " + result.version + " · " + new Date(result.finished).toLocaleString();
  const showDelay = x => x == null ? "—" : x.toFixed(2) + " s";
  $("metrics").replaceChildren(...[
    [r.within_2s + " / " + r.transitions, "Within two seconds"],
    [showDelay(r.delay_s_median), "Median delay"],
    [r.late + " late · " + r.never_proposed_in_transition + " missed", "Outside the target"],
    [r.false_advances, "False suggestions"]
  ].map(([value, heading]) => {
    const item = document.createElement("div");
    const num = document.createElement("strong");
    num.textContent = value;
    item.append(num, heading);
    return item;
  }));
  const holds = Object.keys(r.marked_intervals).map(k => k + " · " +
    (r.marked_intervals[k] ? r.false_during[k] + " false" : "untested"));
  $("report-notes").textContent = "95th percentile " + showDelay(r.delay_s_p95) + ". " +
    holds.join(", ") + ". " + r.manual_only_transitions + " manual transitions. " +
    (result.split === "evaluation" ? "Benchmark · " + r.benchmark + "." : "Use independent recordings to assess accuracy.");
  const rows = [];
  const row = (at, name, detail, late) => {
    const button = document.createElement("button");
    button.type = "button";
    const status = document.createElement("span");
    status.textContent = detail;
    button.append(name, status);
    button.classList.toggle("late", late);
    button.addEventListener("click", () => seek(at));
    rows.push(button);
  };
  for (let i=1; i < marks.length; i++) {
    const mark = marks[i];
    const step = steps.find(s => s.id === mark.passage_id);
    const prior = steps.find(s => s.id === marks[i-1].passage_id);
    const manual = !step?.audio_supported || !prior?.audio_supported;
    const hit = result.proposals.find(p => p.correct && p.passage_id === mark.passage_id);
    row(mark.at_s, step.lines?.[0] || step.id, manual ? "Manual" : hit ? showDelay(hit.delay_s) : "Missed",
        !manual && (!hit || hit.delay_s > 2));
  }
  for (const p of result.proposals.filter(p => !p.correct)) {
    row(p.at_s, "False suggestion · " + p.at_s.toFixed(1) + " s", p.intervals.join(", ") || "Wrong time", true);
  }
  $("outcomes").replaceChildren(...rows);
}
