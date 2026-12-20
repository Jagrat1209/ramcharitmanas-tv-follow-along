import { api, passageCaption, renderPassage } from "./shared.js";

const $ = id => document.getElementById(id);
const statuses = {
  manual: "Manual mode",
  opening: "Loading the recognizer and opening the microphone…",
  ready: "Preparing fresh audio from the selected passage…",
  quiet: "Input is quiet. Holding the current passage.",
  interrupted: "The microphone dropped audio. Holding until fresh input arrives.",
  listening: "Listening for a passage change.",
  refrain: "Refrain or जयकार heard. Holding the current passage.",
  outside: "Outside the supported range. The manual controls are available.",
  end: "End of the supported range. Use the manual controls to continue.",
  manual_form: "Audio paused for this passage. Advance manually to the next चौपाई or दोहा.",
  manual_next: "The next passage uses manual controls. Advance manually through it.",
  recording_limit: "Outside the first recording. Switch to Manual and select Hindi audio alignment to continue.",
  missing_text: "Text is missing here. Holding the current passage.",
  slow: "Processing is falling behind the microphone. Holding for a fresh result.",
};

export function setupSuggest(jumpTo, phoneKey) {
  const headers = {"Content-Type":"application/json"};
  if (phoneKey) {
    headers["X-Paath-Control-Key"] = phoneKey;
    $("audio-help").textContent = "Controls the laptop microphones. Suggest waits for your tap. Auto moves the TV.";
    $("model").querySelector('[value="recording"]').remove();
  }
  const profileNotes = {
    safe: "Waits for a strong match with the next passage.",
    balanced: "Follows the pace of each line and listens for the next opening.",
    aggressive: "Can advance at a sung ending. A repeat may cause an early move.",
    very_aggressive: "Also follows pitch changes when words fade. Repeats or instruments can cause early moves. Watch for yellow."
  };
  let syncedSetup, syncedProfile;
  const profiles = $("live-profiles");
  const fallback = $("timed-fallback");
  const quick = $("quick-audio");
  const panel = $("suggest-controls");
  const mic = $("microphone");
  const extras = {room: $("room-mic"), pickup: $("extra-mic")};
  const roles = {primary:"Main", room:"Room", pickup:"Pickup 2"};
  const engine = $("engine");
  const model = $("model");
  const modelNotes = {
    indic: "Recommended for Paath. Follows the printed Hindi text and estimates line progress.",
    "whisper-base": "Lightweight Hindi transcription. Try Suggest first. Sung words can be missed.",
    "whisper-small": "Larger Hindi transcription model. May take longer to respond on this laptop.",
    whisper: "For an existing local Whisper server. Use Base or Small for automatic startup.",
    recording: "Matches the original first-doha audio on pages 19–20. For playback only."
  };
  const selectionKey = () => model.value === "indic" ? engine.value : model.value;
  function displaySelection(key) {
    if (key in modelNotes) {
      if (!(phoneKey && key==="recording")) model.value = key;
    } else if (Array.from(engine.options).some(o => o.value === key)) {
      model.value = "indic";
      engine.value = key;
    }
  }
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
    // An older Python process can serve newer HTML from disk.
    const supported = key => state?.tracking_modes?.includes(key) ??
      (state?.event_modes && (key !== "very_aggressive" || typeof state.melody === "boolean"));
    quick.hidden = !active;
    $("manual-now").disabled = changing || !state;
    document.body.classList.toggle("audio-on",Boolean(active));
    if (state) {
      for (const option of engine.options) if (profileNotes[option.value]) option.disabled = !supported(option.value);
      if (!state.event_modes && profileNotes[engine.value]) engine.value = "alignment";
    }
    for (const key of ["whisper-base","whisper-small"]) {
      const opt = model.querySelector('[value="'+key+'"]');
      opt.disabled = !state?.models?.includes(key);
      const label = (key==="whisper-base" ? "Whisper Base" : "Whisper Small") +
        (state && opt.disabled ? " · not installed" : "");
      if (opt.textContent!==label) opt.textContent = label;
    }
    const running = active && !state.is_input_test;
    model.hidden = Boolean(running && (state.is_practice || (phoneKey && state.profile==="recording")));
    $("model-state").textContent = !state ? "Connecting" : running ?
      (state.status==="opening" ? "Starting" : state.is_practice ? "Practice" : "In use") :
      changing ? "Updating" : "On laptop";
    $("model-panel").classList.toggle("in-use", Boolean(running));
    const note = state && model.value==="indic" && !supported("very_aggressive")
      ? "Very Aggressive needs the updated server. Close the old Paath console, run Launch Paath.cmd and refresh this page."
      : running ? (model.hidden ? state.engine :
      "Stop audio to change the recognition model.") : modelNotes[model.value];
    if ($("model-note").textContent !== note) $("model-note").textContent = note;
    $("mode-setup").hidden = model.value!=="indic" || Boolean(active);
    $("multi-input").hidden = !state?.multi_input;
    engine.querySelector('[value="alternating"]').disabled = !state?.multi_input;
    engine.querySelector('[value="sensitive"]').disabled = !state?.multi_input;
    $("prediction-note").textContent = engine.value === "paced"
      ? "Trial for steady solo singing. A completed चौपाई can advance before an unexpected repeat. Try Suggest first."
      : engine.value === "alternating"
      ? "Estimates the return of the next singer. A pause or a repeat can change the timing. Try Suggest first."
      : engine.value === "sensitive"
      ? "Accepts weaker matches. Chants caused false suggestions in testing. Try Start Suggest before Auto."
      : "Hindi alignment waits for the next opening.";
    if (profileNotes[engine.value]) $("prediction-note").textContent = profileNotes[engine.value];
    const disabled = !state || loading || changing;
    const live = active && !state.is_input_test && !state.is_practice && state.setup;
    $("timing-option").hidden = typeof state?.timed_fallback !== "boolean" ||
      model.value !== "indic" || !profileNotes[engine.value] || (active && !live) ||
      (phoneKey && state?.profile==="recording");
    if (!changing) fallback.checked = Boolean(state?.timed_fallback);
    fallback.disabled = disabled || state?.closing || state?.status==="opening";
    const help = !fallback.checked ? "Off. Timing alone won’t move the TV." :
      live && !state.auto ? "On. Timed suggestions wait for your tap." :
      "On. If the next line is missed, Auto moves 1.2 s after the estimated end of the चौपाई.";
    if ($("fallback-note").textContent !== help) $("fallback-note").textContent = help;
    $("change-auto").hidden = !live;
    $("change-auto").disabled = disabled;
    $("change-auto").textContent = state?.auto ? "Use Suggest" : "Use Auto";
    $("accept-proposal").disabled = disabled || !displayed || (phoneKey && state?.is_practice);
    $("tv-key").hidden = !running;
    $("tv-key").dataset.state = state?.tracking_light || "";
    profiles.hidden = !live || model.value!=="indic" || state.profile==="recording";
    for (const button of profiles.children) {
      button.setAttribute("aria-pressed",String(state?.profile === button.dataset.profile));
      button.disabled = disabled || state?.status === "opening" || !supported(button.dataset.profile);
    }
    mic.disabled = disabled || active || !mic.value;
    for (const select of Object.values(extras)) {
      select.disabled = disabled || active || selectedInput()?.host !== "Windows WASAPI" || select.options.length < 3;
      for (const option of select.options) {
        option.disabled = !!option.value && (option.value === mic.value ||
          Object.values(extras).some(other => other !== select && other.value === option.value));
      }
    }
    model.disabled = engine.disabled = disabled || active || state?.closing;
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
    if (state?.setup && syncedSetup !== state.instance+state.setup.id && !state.is_practice) syncDevices();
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
    $("audio-source").textContent = state?.is_practice ? state.practice_reader || "Recording on laptop" :
      state?.active ? [testing || profileNotes[state.profile] || model.value!=="indic" ? "" : state.engine,
        state.setup?.name || mic.selectedOptions[0]?.textContent].filter(Boolean).join(" · ") : "";
    const mode = state?.auto ? "Auto" : "Suggest";
    $("suggest-mode").textContent = !state?.active ? "Manual" :
      testing ? "Input test" : paused ? mode + " paused" : playing ? "Practice · " + mode : mode;
    $("live-summary").textContent = [$("suggest-mode").textContent,
      !testing && !playing && profileNotes[state?.profile] ? engine.querySelector('[value="'+state.profile+'"]').textContent : "",
      state?.recovery ? "Check skip" : state?.proposal ? "Next ready" :
      state?.tracking_light==="estimated" ? (state.melody ? "Melody" : "Estimated") : state?.tracking_light==="lost" ? "No match" :
      state?.status==="quiet" ? "Quiet" : ""].filter(Boolean).join(" · ");
    stop.textContent = testing ? "Stop test" : "Manual";
    info.hidden = !state?.practice_enabled || (state.active && !playing);
    info.textContent = playing
      ? "Recording · " + Math.floor(state.practice_s) + " s · " +
        (state.auto ? "The TV advances on a match." : "Use Next when a suggestion appears.") + " Microphone off."
      : take.value === "known" ? "Known playback compares the first recording with itself. Select a block on pages 19–20."
      : "Practice uses the selected recognition model. Start on a passage marked in the recording.";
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
    if (state?.profile && syncedProfile !== state.instance+state.profile) {
      displaySelection(state.profile);
      syncedProfile = state.instance + state.profile;
    }
    $("analysis-time").textContent = [state?.stage === "listening" ? "" : state?.stage, state?.period ? state.period+" s per block" : "",
      state?.latency_ms ? "Analysis " + state.latency_ms + " ms" : ""].filter(Boolean).join(" · ");
    const located = state?.active && Number.isFinite(state.progress);
    $("phrase-location").hidden = !located;
    if (located) $("phrase-progress").value = state.progress;
    $("audio-wait").textContent = located && state.progress >= 90
      ? "Listening for the next opening." : "Waiting for a clear match.";
    if (Number.isFinite(state?.turn_remaining) && state.turn_remaining >= -2.1) {
      $("audio-wait").textContent = state.turn_remaining > 0
        ? "Estimated return in " + Math.ceil(state.turn_remaining) + " s. Listening for the next line."
        : "Listening for the returning singer.";
    }
    if (Number.isFinite(state?.estimate_in)) {
      const seconds = state.estimate_in.toFixed(1);
      $("audio-wait").textContent = (state.auto ? "Timed move in " : "Timed suggestion in ") + seconds + " s";
    } else if (state?.tracking_light==="estimated" && !state.proposal) {
      $("audio-wait").textContent = state.melody
        ? "Melody detected. Check the passage." : "Timing estimate. Check the passage.";
    } else if (state?.tracking_light==="lost" && !state?.recovery) {
      $("audio-wait").textContent = "No clear match. Check the passage and use Next if needed.";
    }
    $("input-level").hidden = !state?.active || paused || !!Object.keys(state.input_levels || {}).length;
    meter.value = state?.level || 0;
    const levels = $("mic-levels");
    const entries = Object.entries(state?.input_levels || {});
    levels.hidden = !entries.length || !state?.active || paused;
    if (!levels.hidden) levels.replaceChildren(...entries.map(([role,value]) => {
      const row = document.createElement("div");
      const bar = document.createElement("meter");
      bar.max = 1;
      bar.value = Math.min(1, Math.sqrt((value || 0) / 8000));
      bar.setAttribute("aria-label", roles[role] + " input");
      const selected = role === state.selected_role;
      row.classList.toggle("selected", selected);
      row.append(roles[role] + (value == null ? " · lost" : selected ? " · selected" : ""), bar);
      return row;
    }));
    const proposal = state?.proposal || state?.recovery;
    $("proposal-title").textContent = state?.recovery ? "Possible skip · check before moving" :
      state?.proposal_estimated ? (state.melody ? "Melody detected · check next passage" : "Estimated next passage") : "Next passage";
    if (proposal) $("audio-wait").hidden = true;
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

  function syncDevices() {
    if (!devices.length) return;
    const {device,name,host,id} = state.setup;
    const inputs = typeof device === "object" ? device : {primary:device};
    const main = devices.find(d => d.id === inputs.primary && d.name === name && d.host === host);
    if (!main) return;
    if (host !== "Windows WASAPI") compatibility.checked = true;
    showInputs(main);
    for (const [key, select] of Object.entries(extras)) select.value = inputs[key] ?? "";
    syncedSetup = state.instance+id;
    buttons();
  }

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
    const retained = chosen && (shown.find(d => d.id === chosen.id && d.name === chosen.name && d.host === chosen.host)
      || shown.find(d => d.name === chosen.name && d.host === chosen.host));
    if (retained) mic.value = retained.id;
    for (const select of Object.values(extras)) {
      const old = select.selectedOptions[0];
      const options = Array.from(mic.options).filter(o => windowsInputs.some(d => String(d.id) === o.value));
      select.replaceChildren(new Option("Off", ""), ...options.map(o => o.cloneNode(true)));
      const found = old?.value && options.find(o => o.title === old.title && o.value === old.value);
      select.value = found && found.value !== mic.value ? found.value : "";
    }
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
        method: "POST", headers,
        body: JSON.stringify({action:"refresh-inputs"}), timeout:12000
      }) : await api("/api/suggest/inputs", {timeout:12000});
      showInputs(chosen);
      if (state?.setup && syncedSetup !== state.instance+state.setup.id) syncDevices();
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

  async function setMode(action, fields={}) {
    if (!state || changing) return;
    changing = true;
    clearProposal();
    buttons();
    error();
    try {
      const {revision,instance} = state;
      const selection = {};
      const device = selectedInput();
      if (device) Object.assign(selection, {input_name:device.name, input_host:device.host});
      if (state.multi_input && device?.host === "Windows WASAPI") {
        selection.additional_inputs = Object.entries(extras).filter(([,s]) => s.value)
          .map(([role,s]) => ({role, ...devices.find(d => String(d.id) === s.value)}));
      }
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
        headers,
        body: JSON.stringify({ action, instance, engine: selectionKey(),
          device: Number(mic.value), revision, ...selection, ...fields }),
      });
      render(incoming.suggest);
    } catch (failure) {
      if (action === "choose" || action === "fallback") {
        displaySelection(state?.profile || "balanced");
        panel.open = true;
      }
      error(failure.message || "Could not change Suggest mode.");
    } finally {
      changing = false;
      if (localPlayback && !state?.active) endPlayback();
      buttons();
    }
  }

  async function loadTakes() {
    if (phoneKey || !panel.open || state?.active || changing) return;
    try {
      const data = await api("/api/rehearsals");
      if (state?.active || changing) return;
      const old = take.value;
      saved = data.takes.filter(item => item.split === "tuning");
      while (take.options.length > 2) take.remove(2);
      for (const item of saved) take.add(new Option(item.reader + " · " +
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
  mic.addEventListener("change", () => {
    for (const select of Object.values(extras)) if (select.value === mic.value) select.value = "";
    buttons();
  });
  for (const select of Object.values(extras)) select.addEventListener("change", buttons);
  function choose() {
    if (state?.models) setMode("choose");
    else buttons();
  }
  engine.addEventListener("change", choose);
  fallback.addEventListener("change", () => setMode("fallback",{enabled:fallback.checked}));
  model.addEventListener("change", choose);
  compatibility.addEventListener("change", () => showInputs());
  $("refresh-mics").addEventListener("click", scan);
  inputTest.addEventListener("click", () => setMode("test-input"));
  start.addEventListener("click", () => setMode("start"));
  auto.addEventListener("click", () => setMode("auto"));
  practice.addEventListener("click", () => setMode("practice"));
  practiceAuto.addEventListener("click", () => setMode("practice-auto"));
  stop.addEventListener("click", () => setMode("stop"));
  $("manual-now").addEventListener("click", () => setMode("stop"));
  $("change-auto").addEventListener("click", () => setMode("switch",{auto:!state.auto}));
  $("accept-proposal").addEventListener("click", () => setMode("accept",{target:displayed}));
  for (const button of profiles.children) button.addEventListener("click", () => {
    if (state?.profile !== button.dataset.profile) setMode("mode",{engine:button.dataset.profile});
  });
  panel.hidden = false;
  $("model-panel").hidden = false;
  $("listen-link").hidden = Boolean(phoneKey);
  if (location.hash === "#suggest-controls") panel.open = true;
  return { render, clearProposal };
}
