const devanagariDigits = "०१२३४५६७८९";
export const readingBoundary = { previous: "पाठ का आरम्भ", next: "इस अंश का अंत" };

export function bindRecitalKeys(move) {
  const arrows = new Map([
    ["ArrowRight", "next"], ["ArrowLeft", "previous"],
    ["ArrowDown", "next_doha"], ["ArrowUp", "previous_doha"],
  ]);
  document.addEventListener("keydown", event => {
    const action = arrows.get(event.key);
    if (!action || event.defaultPrevented || event.isComposing || event.altKey || event.ctrlKey ||
        event.metaKey || event.shiftKey || event.target.isContentEditable ||
        event.target.closest?.("input, textarea, select, audio, video, [role=slider]")) return;
    event.preventDefault();
    if (!event.repeat) move(action);
  });
}

// An already running server reads the latest browser files from disk. Before
// V2.6 it only accepted ordinary jumps. The page index also includes unnumbered
// dohas that are absent from Quick jump.
async function adjacentDoha(current, forward) {
  const pages = await api("/api/pages");
  const start = pages.indexOf(current.printed_pages[0]);
  const direction = forward ? 1 : -1;
  for (let i = start; i >= 0 && i < pages.length; i += direction) {
    const entries = await api(`/api/passages?page=${pages[i]}`);
    if (!forward) entries.reverse();
    for (const entry of entries) {
      const step = entry.current;
      if (step.form === "दोहा" && direction * (step.order - current.order) > 0) return step.step_id;
    }
  }
  return null;
}

export async function moveRecital(action, fields, state, phoneKey) {
  if ((action === "next_doha" || action === "previous_doha") && state.has_next_doha === undefined) {
    const target = await adjacentDoha(state.current, action === "next_doha");
    const latest = await api("/api/state");
    if (!target || latest.current.step_id !== state.current.step_id) return latest;
    action = "jump";
    fields = { step_id: target };
  }
  return api("/api/state", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(phoneKey ? { "X-Paath-Control-Key": phoneKey } : {}),
    },
    body: JSON.stringify({ action, ...fields }),
  });
}

export function hindiNumber(number) {
  return String(number).replace(/[0-9]/g, digit => devanagariDigits[Number(digit)]);
}

export function pageLabel(step) {
  return `मुद्रित पृष्ठ ${step.printed_pages.map(hindiNumber).join("–")}`;
}

export function passageCaption(step) {
  return [step.verse_number && `${step.form} ${step.verse_number}`, pageLabel(step), step.location]
    .filter(Boolean).join(" · ");
}

export function renderPassage(element, step, boundary = "") {
  const form = step?.form;
  element.dataset.group = { "चौपाई": "chaupai", "दोहा": "doha" }[form] || (form ? "other" : "");
  if (step?.fragments) {
    element.setAttribute("role", "img");
    element.setAttribute("aria-label", step.lines?.join(" ") || passageCaption(step));
    element.replaceChildren(...step.fragments.map(part => {
      const ink = document.createElement("span");
      ink.className = "book-ink";
      ink.style.aspectRatio = `${part.width} / ${part.height}`;
      ink.style.maskImage = `url("/book/${part.file}")`;
      ink.style.maskSize = `100% ${part.sheet_height / part.height * 100}%`;
      ink.style.maskPosition = `center ${part.top / (part.sheet_height - part.height || 1) * 100}%`;
      return ink;
    }));
    return;
  }
  element.removeAttribute("role");
  element.removeAttribute("aria-label");
  const lines = step?.lines || [boundary];
  element.replaceChildren(...lines.map(text => {
    const line = document.createElement("span");
    line.textContent = text;
    return line;
  }));
}

export function renderReadings(state) {
  for (const slot of document.querySelectorAll("[data-slot]")) {
    const name = slot.dataset.slot;
    const step = state[name];
    const verse = slot.querySelector(".verse");
    slot.hidden = false;
    slot.classList.toggle("boundary", !step);
    slot.dataset.step = step?.step_id || "";
    renderPassage(verse, step, readingBoundary[name]);
  }
}

export async function api(path, { timeout = 3500, ...options } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(path, { signal: controller.signal, cache: "no-store", ...options });
    const data = await response.json();
    if (!response.ok) {
      const error = new Error(data.error || "The local app could not complete that request.");
      error.status = response.status;
      throw error;
    }
    return data;
  } finally {
    clearTimeout(timer);
  }
}
