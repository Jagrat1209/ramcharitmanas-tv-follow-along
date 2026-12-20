"""Route simultaneous Windows inputs to a single live decoder, without summing echoes."""
from contextlib import ExitStack
import time

from audio_input import AudioError, QUIET_RMS


def selected_devices(command, inputs):
    """Resolve a saved name again after Windows renumbers a device."""
    primary = command.get("device")
    extras = command.get("additional_inputs", [])
    if not isinstance(extras, list) or len(extras) > 2:
        raise ValueError("Choose at most one extra pickup and one room input.")
    if not extras and not command.get("input_name"):
        return primary
    available = inputs()
    chosen = {}
    for item in [dict(role="primary", id=primary, name=command.get("input_name"),
                      host=command.get("input_host")), *extras]:
        if not isinstance(item, dict) or item.get("role") not in ("primary","pickup","room") or item["role"] in chosen:
            raise ValueError("Select each input only once.")
        matches = [d["id"] for d in available if (d["name"],d["host"]) == (item.get("name"),item.get("host"))]
        if type(item.get("id")) is int and item["id"] in matches:
            device = item["id"]
        elif len(matches) == 1:
            device = matches[0]
        else:
            raise ValueError("The selected input changed. Refresh inputs and select it again.")
        if extras and item.get("host") != "Windows WASAPI":
            raise ValueError("Use Windows WASAPI inputs for simultaneous microphones.")
        if device in chosen.values():
            raise ValueError("Select the K9 receiver once. Use a different device for the room.")
        chosen[item["role"]] = device
    return chosen if extras else chosen["primary"]


def quality(window):
    """Prefer modulated, unclipped input over loud steady backing or digital silence."""
    try:
        import numpy as np
    except ImportError as error:
        raise AudioError("Multiple microphones need NumPy. Use the audio installation in README.md.") from error
    if window.duration < .16:
        return 0.
    x = np.frombuffer(window.trailing(.8).pcm, "<i2").astype("float32")
    n = round(.02 * window.rate) * window.channels
    rms = np.sqrt(np.mean(x[-(len(x)//n*n):].reshape(-1,n)**2, axis=1))
    low, high = np.percentile(rms,(15,85))
    if high < QUIET_RMS or max(rms[-7:]) < QUIET_RMS * .6:
        return 0.
    dynamics = min(1., (high/(low+10)-1)/3)
    clipping = min(1., 20*float(np.mean(np.abs(x) >= 32500)))
    return max(0., .23 + .6*dynamics + .17*min(1.,high/600) - clipping)


class MicBank:
    def __init__(self, devices, canceled, factory):
        self.stack = ExitStack()
        self.mics = {}
        self.levels = {}
        self.selected = self.candidate = None
        self.switched = False
        self.lost_source = False
        try:
            for role, device in devices.items():
                self.mics[role] = self.stack.enter_context(factory(device,canceled))
        except BaseException:
            self.stack.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.stack.close()

    def window(self, since):
        windows, scores = {}, {}
        now = time.monotonic()
        for role,mic in self.mics.items():
            try:
                w = mic.window(since)
                if now-w.end > .45:
                    continue
                windows[role] = w
            except AudioError:
                continue
            score = quality(w)
            scores[role] = score * (.70 if role == "room" else 1.)
        if not windows:
            raise AudioError("All inputs stopped. Refresh microphones and restart listening.")
        self.levels = {role:windows[role].level() if role in windows else None for role in self.mics}
        best = max(scores,key=scores.get)
        old = self.selected
        # A breath can make the noisy room seem stronger for one pass. Wait
        # for two wins before moving to the room, but use the next pickup
        # immediately when the old one goes quiet. Never wait on a lost device.
        candidate = None
        if old in scores and best != old:
            if scores[best] <= scores[old] + .16:
                best = old
            elif (best == "room" or (scores[old] > 0 and old != "room")) and self.candidate != best:
                candidate, best = best, old
        self.candidate = candidate
        self.switched = old is not None and old != best
        self.lost_source = old is not None and old not in windows
        self.selected = best
        self.quality = scores[best]
        return windows[best]

    def interrupted(self, end):
        return self.mics[self.selected].interrupted(end)

    def take_new(self, after):
        """New audio from the selected input only. `after` is a dict of counts per input."""
        counts, window = {}, None
        for role, mic in self.mics.items():
            if not hasattr(mic, "take_new"):
                continue
            got, counts[role] = mic.take_new((after or {}).get(role, mic.count if after is None else 0))
            if role == self.selected:
                window = got
        return window, counts

    def fresh(self, since):
        return self.mics[self.selected].window(since)

