// Draw only a compact per-20 ms envelope. The time axis is the saved PCM timeline.
const $ = id => document.getElementById(id);
const RATE = 16000;
const BIN = 320;

export function timestamp(time) {
  const hundredths = Math.round(time * 100);
  return Math.floor(hundredths / 6000) + ":" + ((hundredths % 6000) / 100).toFixed(2).padStart(5, "0");
}

function envelope(buffer) {
  const view = new DataView(buffer);
  let at = 12;
  while (at + 8 <= buffer.byteLength) {
    const count = view.getUint32(at + 4, true);
    if (view.getUint32(at) === 0x64617461) {
      const length = Math.floor(Math.min(count, buffer.byteLength - at - 8) / 2);
      if (!length) return;
      const pcm = new Int16Array(buffer, at + 8, length);
      const bins = new Float32Array(Math.ceil(length / BIN));
      let peak = 0, hot = 0, maxRms = 0;
      for (let i = 0; i < length; i += BIN) {
        const end = Math.min(length, i + BIN);
        let energy = 0;
        for (let j = i; j < end; j++) {
          const amplitude = Math.abs(pcm[j]);
          if (amplitude >= 32760) hot++;
          if (amplitude > peak) peak = amplitude;
          energy += amplitude * amplitude;
        }
        const rms = Math.sqrt(energy / (end - i));
        maxRms = Math.max(maxRms, rms);
        bins[i / BIN] = rms;
      }
      const warning = maxRms < 90 ? "The audio is too quiet for reliable tracking." :
        hot > 0.001 * length ? "Possible clipping. Check the loudest sections by ear." : "";
      const level = peak ? "Peak " + (20 * Math.log10(peak / 32768)).toFixed(1) + " dBFS" : "No audio signal";
      return {bins, maxRms: Math.max(1, maxRms), duration: length / RATE, warning, level};
    }
    at += 8 + count + count % 2;
  }
}

export function setupTimeline(player, seek, cues) {
  const canvas = $("signal");
  const zoom = $("zoom");
  const check = $("sound-check");
  const ctx = canvas.getContext("2d");
  let data, zoomed = false, generation = 0;
  let low = 0, high = 0;
  function draw() {
    if (!data || !ctx) return;
    const time = player.currentTime;
    const span = zoomed ? Math.min(data.duration, 10) : data.duration;
    if (!zoomed || time < low || time >= high || high === low) {
      low = zoomed ? Math.min(Math.max(0, time - 3), data.duration - span) : 0;
      high = low + span;
    }
    const rect = canvas.getBoundingClientRect();
    const unit = window.devicePixelRatio || 1;
    const w = Math.round(rect.width * unit), h = Math.round(rect.height * unit);
    if (!w || !h) return;
    if (canvas.width !== w) canvas.width = w;
    if (canvas.height !== h) canvas.height = h;
    ctx.clearRect(0, 0, w, h);
    const x = t => (t - low) * w / span;
    const {marks, intervals} = cues();
    ctx.fillStyle = "#543420";
    for (const hold of intervals) ctx.fillRect(x(hold.start_s), 0, x(hold.end_s) - x(hold.start_s), h);
    const step = Math.max(1, Math.round(unit * 2));
    const bin = px => Math.floor((low + px / w * span) * RATE / BIN);
    for (let i = 0; i < w; i += step) {
      const first = bin(i);
      const end = Math.min(data.bins.length, Math.max(first + 1, bin(i + step)));
      let value = 0;
      for (let b = first; b < end; b++) value = Math.max(value, data.bins[b]);
      const height = Math.max(2, 0.87 * h * Math.sqrt(value / data.maxRms));
      ctx.fillStyle = i < x(time) ? "#ff9c46" : "#828282";
      ctx.fillRect(i, (h - height) / 2, step * 0.75, height);
    }
    for (const cue of marks) {
      const pos = x(cue.at_s);
      ctx.fillStyle = cue.source === "draft" ? "#d4b4ee" : "#ffffff";
      ctx.fillRect(pos, 0, unit, h);
      ctx.fillRect(pos, 0, 5 * unit, 7 * unit);
    }
    ctx.fillStyle = "#ff775d";
    ctx.fillRect(Math.max(0, x(time) - unit), 0, 2 * unit, h);
    $("elapsed").textContent = timestamp(time) + " / " + timestamp(data.duration);
    canvas.setAttribute("aria-valuenow", time.toFixed(2));
    canvas.setAttribute("aria-valuetext", timestamp(time));
  }

  function setZoom(value) {
    zoomed = value;
    zoom.textContent = value ? "Show full clip" : "Zoom to 10 s";
    zoom.setAttribute("aria-pressed", String(value));
    low = high = 0;
    draw();
  }
  function clear() {
    generation++;
    data = undefined;
    $("timeline").hidden = true;
    setZoom(false);
  }
  async function load(blob) {
    const request = ++generation;
    try {
      const input = await blob.arrayBuffer();
      if (request !== generation || !ctx) return;
      data = envelope(input);
      if (!data) return;
      check.textContent = [data.level, data.warning].filter(Boolean).join(" · ");
      check.classList.toggle("warning", Boolean(data.warning));
      canvas.setAttribute("aria-valuemax", data.duration.toFixed(2));
      zoom.hidden = data.duration <= 10;
      $("timeline").hidden = false;
      draw();
    } catch {
      // An unavailable waveform should never interrupt marking or playback.
      if (request === generation) clear();
    }
  }
  canvas.addEventListener("click", event => {
    const bounds = canvas.getBoundingClientRect();
    seek(low + (high - low) * (event.clientX - bounds.left) / bounds.width);
    canvas.focus();
  });
  canvas.addEventListener("keydown", e => {
    if (!data || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      seek(player.currentTime + (e.key === "ArrowLeft" ? -0.1 : 0.1));
    } else if (e.key === " ") {
      e.preventDefault();
      if (e.repeat) return;
      if (player.paused) player.play().catch(() => {});
      else player.pause();
    }
  });
  zoom.addEventListener("click", () => { setZoom(!zoomed); canvas.focus(); });
  player.addEventListener("timeupdate", draw);
  player.addEventListener("seeked", draw);
  new ResizeObserver(draw).observe(canvas);
  return {load, clear, draw};
}
