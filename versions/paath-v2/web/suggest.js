import { api, passageCaption, renderPassage } from "./shared.js";

const $ = id => document.getElementById(id);
const statuses = {
  manual: "Manual mode",
  opening: "Loading the recognizer and opening the microphone…",
  ready: "Preparing fresh audio from the selected passage…",
  quiet: "Input is quiet. Holding the current passage.",
  interrupted: "The microphone dropped audio. Holding until fresh input arrives.",
  listening: "Listening for a passage change.",
  refrain: "Post-दोहा refrain heard. Holding the current passage.",
  outside: "Outside the supported range. The manual controls are available.",
  end: "End of the supported range. Use the manual controls to continue.",
  manual_form: "Audio paused for this passage. Advance manually to the next चौपाई or दोहा.",
  manual_next: "The next passage uses manual controls. Advance manually through it.",
  recording_limit: "Outside the first recording. Switch to Manual and select Hindi audio alignment to continue.",
  missing_text: "Text is missing here. Holding the current passage.",
  slow: "Processing is falling behind the microphone. Holding for a fresh result.",
};

export function setupSuggest(jumpTo) {
  const panel = $("suggest-controls");
  const mic = $("microphone");
  const engine = $("engine");
  const start = $("start-suggest");
  const auto = $("start-auto");
  const inputTest = $("test-input");
  const compatibility = $("compat-inputs");
  const stop = $("stop-suggest");
  const practice = $("start-practice");
  const practiceAuto = $("practice-auto");
  const take = $("take");
  let saved = [];
  let devices = [];
  const chosenTake = () => saved.find(entry => entry.revision === take.value);
  const audio = $("practice-audio");
  const info = $("practice-info");
  const micError = $("mic-error");
  const suggestion = $("suggestion");
  const meter = $("mic-level");
  const status = $("suggest-status");
  let state;
  let lastState;
  let loading = false;
  let changing = false;
  let lastInputScan = -Infinity;
  let displayed;
  let localPlayback = false;

  function endPlayback() {
    localPlayback = false;
    audio.pause();
    if (audio.src) URL.revokeObjectURL(audio.src);
    audio.removeAttribute("src");
  }

  function buttons() {
    const active = state?.active;
    const disabled = !state || loading || changing;
    mic.disabled = disabled || active || !mic.value;
    engine.disabled = disabled || active;
    start.disabled = disabled || !state?.can_start || !mic.value;
    start.hidden = Boolean(active);
    auto.disabled = start.disabled;
    auto.hidden = start.hidden || typeof state?.auto !== "boolean";
    inputTest.hidden = Boolean(active) || typeof state?.is_input_test !== "boolean";
    inputTest.disabled = disabled || state?.closing || !mic.value;
    compatibility.disabled = disabled || Boolean(active) || !devices.some(d => d.host !== "Windows WASAPI");
    $("practice-options").hidden = Boolean(active) || !state?.practice_enabled;
    practice.hidden = $("practice-options").hidden;
    $("take-start").disabled = !state || changing || active;
    take.disabled = !state || changing || active;
    practice.disabled = changing || !state?.can_start;
    practiceAuto.disabled = practice.disabled;
    practiceAuto.hidden = practice.hidden || typeof state?.auto !== "boolean";
    stop.hidden = !active;
    stop.disabled = changing || !state;
    $("refresh-mics").disabled = disabled || active || state?.closing;
  }

  function clearProposal() {
    displayed = undefined;
    suggestion.hidden = true;
    $("audio-wait").hidden = !state?.active || state.is_input_test;
  }

  function render(incoming) {
    if (incoming && lastState?.instance === incoming.instance && lastState.revision > incoming.revision) return;
    if (incoming) lastState = incoming;
    state = incoming;
    if (state?.ranges?.length) {
      const ranges = state.ranges.map(({kand, first_page, last_page}) =>
        kand + " " + (first_page === last_page ? first_page : first_page + "–" + last_page));
      $("suggest-mode").title = "चौपाई and दोहा · printed pages · " + ranges.join(" · ");
    }
    const testing = state?.is_input_test;
    const paused = state?.active && !testing && !state.can_start;
    const playing = state?.practice_s != null;
    panel.classList.toggle("running", Boolean(state?.active));
    $("audio-wait").hidden = testing || !state?.active || Boolean(state.proposal);
    $("audio-source").hidden = !state?.active;
    $("audio-source").textContent = state?.is_practice ? [state.practice_reader, state.engine].filter(Boolean).join(" · ") :
      state?.active ? [testing ? "" : state.engine, mic.selectedOptions[0]?.textContent].filter(Boolean).join(" · ") : "";
    const mode = state?.auto ? "Auto" : "Suggest";
    $("suggest-mode").textContent = !state?.active ? "Manual" :
      testing ? "Input test" : paused ? mode + " paused" : playing ? "Practice · " + mode : mode;
    stop.textContent = testing ? "Stop test" : "Switch to Manual";
    info.hidden = !state?.practice_enabled || (state.active && !playing);
    info.textContent = playing
      ? "Recording · " + Math.floor(state.practice_s) + " s · " +
        (state.auto ? "The TV advances on a match." : "Use Next when a suggestion appears.") + " Microphone off."
      : take.value === "known" ? "Known playback compares the first recording with itself. Select a block on pages 19–20."
      : "Hindi alignment uses the same model as live Suggest. The selected passage must be marked in the recording.";
    if (playing && localPlayback && audio.readyState >= 1) {
      if (Math.abs(audio.currentTime - state.practice_s) > 0.45) audio.currentTime = state.practice_s;
      if (audio.paused && !audio.ended) audio.play().catch(() => {
        error("Could not play the recording. Stop practice and check browser audio permissions.");
      });
    } else if (!state?.active && !changing && localPlayback) {
      endPlayback();
    }
    const message = state?.closing ? "Finishing the last audio window…" :
      testing ? ({opening: "Opening the selected input…", input_quiet: "Input is quiet. Speak into each mic.",
                  input_signal: "Signal detected. Check each mic in turn."}[state.status] || "Checking input…") :
      state?.is_practice && state.status === "opening" ? "Preparing the recording…" : state
      ? (state.detail || statuses[state.status === "manual" && !state.can_start ? state.availability : state.status])
      : "Waiting for the local Paath server.";
    if (status.textContent !== message) status.textContent = message;
    if (state?.active && !state.is_practice && !testing) {
      engine.value = state.engine.includes("whisper") ? "whisper" :
        state.engine.includes("recording") ? "recording" : "alignment";
    }
    $("analysis-time").textContent = state?.latency_ms ? "Analysis " + state.latency_ms + " ms" : "";
    $("input-level").hidden = !state?.active || paused;
    meter.value = state?.level || 0;
    const proposal = state?.proposal;
    if (proposal && proposal.id !== displayed) {
      $("suggestion-location").textContent = passageCaption(proposal);
      renderPassage($("suggestion-verse"), proposal);
      displayed = proposal.id;
      suggestion.hidden = false;
    } else if (!proposal) {
      clearProposal();
    }
    buttons();
    if (lastInputScan === -Infinity) refreshOpenPanel();
  }

  function error(message = "") {
    micError.textContent = message;
    micError.hidden = !message;
  }

  const selectedInput = () => devices.find(device => String(device.id) === mic.value);

  function showInputs(chosen = selectedInput()) {
    const windowsInputs = devices.filter(device => device.host === "Windows WASAPI");
    const shown = compatibility.checked || !windowsInputs.length ? devices : windowsInputs;
    mic.replaceChildren(...shown.map(input => {
      const builtIn = input.name.startsWith("Microphone Array") && input.name.includes("Intel");
      const name = builtIn && input.host === "Windows WASAPI" ? "Built-in laptop mic" : input.name;
      const label = input.host === "Windows WASAPI" ? name : name + " · " + input.host;
      const option = new Option(label, input.id);
      option.title = input.name + " · " + input.host;
      return option;
    }));
    const retained = chosen && shown.find(d => d.name === chosen.name && d.host === chosen.host);
    if (retained) mic.value = retained.id;
    const more = devices.length - shown.length;
    $("input-count").textContent = !devices.length ? "" : more ? more + " compatibility inputs hidden" :
      !windowsInputs.length ? "Windows reported compatibility inputs only" : "";
    buttons();
  }

  async function scan() {
    if (!state || loading || changing || state.active || state.closing) return;
    lastInputScan = performance.now();
    loading = true;
    const chosen = selectedInput();
    error();
    buttons();
    try {
      // Older Paath servers can still be open on other ports. They serve the
      // same updated browser files but only understand the read-only input list.
      devices = typeof state.is_input_test === "boolean" ? await api("/api/suggest", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({action:"refresh-inputs"}), timeout:12000
      }) : await api("/api/suggest/inputs", {timeout:12000});
      showInputs(chosen);
      if (!devices.length) error("Windows reported no accessible audio inputs.");
    } catch (failure) {
      error(failure.message || "Could not list Windows microphones.");
    } finally {
      loading = false;
      buttons();
    }
  }

  function refreshOpenPanel(force = false) {
    if (panel.open && (force || performance.now() - lastInputScan > 3000)) scan();
  }

  async function setMode(action) {
    if (!state || changing) return;
    changing = true;
    clearProposal();
    buttons();
    error();
    try {
      const revision = state.revision;
      const selection = {};
      const device = selectedInput();
      if (device) Object.assign(selection, {input_name:device.name, input_host:device.host});
      if (action === "practice" || action === "practice-auto") {
        const current = chosenTake();
        const path = current ? "/api/rehearsals/audio?key=" + current.key : "/listen.wav";
        selection.source = current ? "saved" : take.value;
        if (current) Object.assign(selection, {key: current.key, take_revision: current.revision});
        const response = await fetch(path, { cache: "no-store" });
        if (!response.ok) throw new Error("The selected recording could not be opened.");
        audio.preload = "auto";
        audio.src = URL.createObjectURL(await response.blob());
        localPlayback = true;
      }
      const incoming = await api("/api/suggest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, engine: engine.value, device: Number(mic.value), revision, ...selection }),
      });
      render(incoming.suggest);
    } catch (failure) {
      error(failure.message || "Could not change Suggest mode.");
    } finally {
      changing = false;
      if (localPlayback && !state?.active) endPlayback();
      buttons();
    }
  }

  async function loadTakes() {
    if (!panel.open || state?.active || changing) return;
    try {
      const data = await api("/api/rehearsals");
      if (state?.active || changing) return;
      const old = take.value;
      saved = data.takes.filter(item => item.split === "tuning");
      while (take.options.length > 2) take.remove(2);
      for (const item of saved) take.add(new Option(item.reader + " · Hindi alignment · " +
        new Date(item.created).toLocaleString(), item.revision));
      if (saved.some(item => item.revision === old)) take.value = old;
    } catch { /* Manual controls and the prepared take remain available. */ }
  }

  panel.addEventListener("toggle", () => {
    refreshOpenPanel(true);
    loadTakes();
  });
  window.addEventListener("focus", () => {
    refreshOpenPanel();
    loadTakes();
  });
  take.addEventListener("change", () => render(state));
  $("take-start").addEventListener("click", () => jumpTo(chosenTake()?.start || "baal-chaupai-p019-01"));
  mic.addEventListener("change", buttons);
  compatibility.addEventListener("change", () => showInputs());
  $("refresh-mics").addEventListener("click", scan);
  inputTest.addEventListener("click", () => setMode("test-input"));
  start.addEventListener("click", () => setMode("start"));
  auto.addEventListener("click", () => setMode("auto"));
  practice.addEventListener("click", () => setMode("practice"));
  practiceAuto.addEventListener("click", () => setMode("practice-auto"));
  stop.addEventListener("click", () => setMode("stop"));
  panel.hidden = false;
  $("listen-link").hidden = false;
  if (location.hash === "#suggest-controls") panel.open = true;
  return { render, clearProposal };
}
