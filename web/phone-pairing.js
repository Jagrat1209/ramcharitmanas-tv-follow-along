import { api } from "./shared.js";

const $ = id => document.getElementById(id);
const panel = $("phone-controls");
const form = $("phone-enable");
const network = $("phone-network");
const start = $("phone-start");
const stop = $("phone-stop");
const refresh = $("phone-refresh");
const ready = $("phone-ready");
const status = $("phone-status");
const qr = $("phone-qr");
let busy = false;

function render(access) {
  ready.hidden = !access.enabled;
  form.hidden = access.enabled || !access.networks?.length;
  refresh.hidden = access.enabled;
  if (access.enabled) {
    const link = $("phone-link");
    link.href = access.url;
    link.textContent = access.url;
    $("phone-pin").textContent = access.pin;
    qr.src = "/api/phone/qr";
    status.textContent = "Phone access is on.";
  } else {
    qr.removeAttribute("src");
    const selected = network.value;
    network.replaceChildren(...access.networks.map(({ name, address }) =>
      new Option(`${name} · ${address}`, address)));
    if (access.networks.some(({ address }) => address === selected)) network.value = selected;
    status.textContent = access.networks.length
      ? "Choose the laptop’s Wi-Fi address."
      : "Connect the laptop to Wi-Fi, then refresh networks.";
  }
}

async function configure(command) {
  if (busy) return;
  busy = true;
  start.disabled = stop.disabled = refresh.disabled = network.disabled = true;
  status.textContent = command ? "Updating phone access…" : "Checking laptop networks…";
  try {
    const options = command && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(command),
      timeout: 16000,
    };
    render(await api("/api/phone", options || { timeout: 12000 }));
  } catch (error) {
    status.textContent = error.message;
    if (ready.hidden) refresh.hidden = false;
  } finally {
    busy = false;
    start.disabled = stop.disabled = refresh.disabled = network.disabled = false;
  }
}

panel.hidden = false;
panel.addEventListener("toggle", () => {
  if (panel.open) configure();
});
refresh.addEventListener("click", () => configure());
form.addEventListener("submit", event => {
  event.preventDefault();
  configure({ action: "start", address: network.value });
});
stop.addEventListener("click", () => configure({ action: "stop" }));
