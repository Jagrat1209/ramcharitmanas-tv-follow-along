"""Notice when the other singer takes over.

At the Paath two singers alternate: one sings the first line of a passage and
the other the second. A change of singer changes the colour of the voice (the
shape of its spectrum), even when the words are not recognised. This module
looks for a sharp change in that colour between the last second of singing
and the seconds before it.

It cannot know in advance whether the two voices differ enough in this room,
with these microphones and the harmonium. So it only reports changes; the
caller (live_suggest) checks each one against lines located by recognised
words, and acts on changes only once they have proved reliable.

Plain numpy, a few FFTs per hop, about 1 % of one core.
"""

import math
from collections import deque

import numpy as np

RATE = 16000
FRAME = 512            # 32 ms
STEP = 320             # 20 ms
BANDS = 24
CEPSTRA = 12
BEFORE = 2.0           # seconds of voice compared before a candidate change
AFTER = 1.0            # and after it
MIN_FRAMES = 22        # voiced frames needed on each side
SPACING = 1.5          # changes closer than this are one change
MIN_DISTANCE = 1.6     # never report below this distance, whatever the room


def _filters():
    edges = np.geomspace(110, 7000, BANDS + 2)
    bins = np.fft.rfftfreq(FRAME, 1 / RATE)
    bank = np.zeros((BANDS, len(bins)), "float32")
    for i in range(BANDS):
        low, mid, high = edges[i:i + 3]
        rise = (bins - low) / (mid - low)
        fall = (high - bins) / (high - mid)
        bank[i] = np.clip(np.minimum(rise, fall), 0, None)
    n = np.arange(BANDS)
    dct = np.cos(np.pi / BANDS * (n + 0.5)[None, :] * np.arange(1, CEPSTRA + 1)[:, None]).astype("float32")
    return bank, dct


BANK, DCT = _filters()
WINDOW = np.hanning(FRAME).astype("float32")


def distance(before, after):
    """How different the voice is after a point than before it: voice colour
    (cepstra) plus the typical pitch, in semitones / 3."""
    cb, ca = before[:, :CEPSTRA], after[:, :CEPSTRA]
    spread = np.sqrt((cb.var(axis=0) * len(cb) + ca.var(axis=0) * len(ca)) / (len(cb) + len(ca))) + 0.3
    colour = float(np.sqrt(np.mean(((cb.mean(axis=0) - ca.mean(axis=0)) / spread) ** 2)) * 3)
    pb, pa = before[:, CEPSTRA], after[:, CEPSTRA]
    pb, pa = pb[~np.isnan(pb)], pa[~np.isnan(pa)]
    pitch = abs(float(np.median(pb)) - float(np.median(pa))) / 3 if len(pb) >= 8 and len(pa) >= 8 else 0.0
    return colour + pitch


class VoiceTurns:
    def __init__(self):
        self.reset()

    def reset(self):
        self.pending = np.zeros(0, "float32")
        self.pending_end = None
        self.frames = deque()          # (time, energy, cepstra)
        self.energies = deque(maxlen=1000)  # about 20 s, for the noise floor
        self.distances = deque(maxlen=400)  # recent distances: what "no change" looks like here
        self.checked_to = None
        self.last_turn = -math.inf
        self.recent = []               # (time, distance) of local candidates

    def feed(self, samples, end):
        """Add 16 kHz mono float samples ending at monotonic time `end`.
        Returns the times of singer changes found, oldest first."""
        if self.pending_end is not None and end - len(samples) / RATE - self.pending_end > 0.25:
            self.reset()  # a gap in the audio: start afresh
        self.pending = np.concatenate((self.pending, samples.astype("float32")))
        self.pending_end = end
        count = (len(self.pending) - FRAME) // STEP + 1
        if count <= 0:
            return []
        start_time = end - len(self.pending) / RATE
        idx = np.arange(count)[:, None] * STEP + np.arange(FRAME)[None, :]
        block = self.pending[idx] * WINDOW
        power = np.abs(np.fft.rfft(block, axis=1)) ** 2
        energy = np.log(power.sum(axis=1) + 1e-9)
        bands = np.log(power @ BANK.T + 1e-9)
        cep = bands @ DCT.T
        # Pitch by autocorrelation, 70–400 Hz; NaN where unvoiced.
        ac = np.fft.irfft(np.abs(np.fft.rfft(block, 2 * FRAME, axis=1)) ** 2, axis=1)[:, :FRAME]
        low, high = RATE // 400, RATE // 70
        lag = low + np.argmax(ac[:, low:high], axis=1)
        strength = ac[np.arange(count), lag] / (ac[:, 0] + 1e-9)
        pitch = np.where(strength > 0.4, 12 * np.log2(RATE / lag), np.nan)  # semitones
        for i in range(count):
            t = start_time + (i * STEP + FRAME / 2) / RATE
            self.frames.append((t, float(energy[i]), np.append(cep[i], pitch[i])))
            self.energies.append(float(energy[i]))
        self.pending = self.pending[count * STEP:]
        horizon = end - BEFORE - AFTER - 1.0
        while self.frames and self.frames[0][0] < horizon:
            self.frames.popleft()
        return self.check(end)

    def voiced(self):
        if len(self.energies) < 50:
            return []
        floor = float(np.percentile(self.energies, 15))
        peak = float(np.percentile(self.energies, 95))
        cut = floor + 0.35 * (peak - floor)
        return [(t, c) for t, e, c in self.frames if e > cut]

    def check(self, end):
        turns = []
        latest = end - AFTER
        start = latest - 0.5 if self.checked_to is None else self.checked_to
        voiced = self.voiced()
        if not voiced:
            self.checked_to = latest
            return turns
        times = np.array([t for t, _ in voiced])
        ceps = np.array([c for _, c in voiced])
        point = start + 0.1
        while point <= latest:
            before = ceps[(times >= point - BEFORE) & (times < point)]
            after = ceps[(times >= point) & (times < point + AFTER)]
            if len(before) >= MIN_FRAMES and len(after) >= MIN_FRAMES:
                self.recent.append((point, distance(before, after)))
            point += 0.1
        self.checked_to = latest
        # Report a local peak that stands out from what this room usually shows.
        self.recent = [(t, d) for t, d in self.recent if t > latest - 2.0]
        for i, (t, d) in enumerate(self.recent):
            if t > latest - 0.4:
                break
            neighbours = [x for s, x in self.recent if abs(s - t) <= 0.4]
            if d < max(neighbours) or t - self.last_turn < SPACING:
                continue
            if d >= self.threshold():
                turns.append(t)
                self.last_turn = t
        for t, d in self.recent:
            if t <= latest - 0.4 and (not self.distances or t > self.distances[-1][0]):
                self.distances.append((t, d))
        return turns

    def threshold(self):
        if len(self.distances) < 60:
            return math.inf  # still learning what this room sounds like
        values = sorted(d for _, d in self.distances)
        median = values[len(values) // 2]
        spread = values[int(len(values) * 0.84)] - median
        return max(MIN_DISTANCE, median + 2.5 * max(spread, 0.15))


class TurnCheck:
    """Checks reported singer changes against lines located by recognised words.

    A change is a hit when the located progress just before and just after it
    lies on different sides of a line boundary, a miss when both lie well
    inside the same line. Changes are used only while they are reliable.
    """

    NEED = 6          # checked changes before trusting them
    PRECISION = 0.8

    def __init__(self):
        self.points = deque(maxlen=400)   # (time, passage index, fraction)
        self.waiting = []                 # (time, boundaries by passage index)
        self.hits = self.misses = 0
        self.outcomes = deque(maxlen=12)

    def located(self, t, index, fraction):
        self.points.append((t, index, fraction))

    def reported(self, t, boundaries):
        """boundaries: {passage index: [line start fractions, ...]} near time t."""
        self.waiting.append((t, boundaries))

    def settle(self, now):
        keep = []
        for t, boundaries in self.waiting:
            if now - t < 3.0:
                keep.append((t, boundaries))
                continue
            before = [p for p in self.points if t - 3.0 <= p[0] < t - 0.1]
            after = [p for p in self.points if t + 0.2 < p[0] <= t + 3.0]
            if not before or not after:
                continue  # nothing recognised around it: cannot tell
            (_, i0, f0), (_, i1, f1) = before[-1], after[0]
            if i1 == i0 + 1 and f0 >= 0.6 and f1 <= 0.4:
                self.record(True)
            elif i1 == i0:
                starts = boundaries.get(i0, [])
                crossed = any(f0 < s <= f1 for s in starts[1:])
                inside = not crossed and all(min(abs(f0 - s), abs(f1 - s)) > 0.08 for s in starts[1:] + [1.0])
                if crossed:
                    self.record(True)
                elif inside:
                    self.record(False)
        self.waiting = keep

    def record(self, hit):
        self.outcomes.append(hit)
        if hit:
            self.hits += 1
        else:
            self.misses += 1

    def reliable(self):
        checked = len(self.outcomes)
        return checked >= self.NEED and sum(self.outcomes) / checked >= self.PRECISION

    def summary(self):
        checked = len(self.outcomes)
        return {"checked": self.hits + self.misses, "recent_checked": checked,
                "recent_hits": sum(self.outcomes), "reliable": self.reliable()}
