"""Local Hindi CTC acoustic scoring against the current book neighbourhood."""

import json
import os
from functools import lru_cache
from pathlib import Path

from audio_input import AudioError, QUIET_RMS
from audio_sync import DOHA_REFRAIN, Match


MODEL_DIR = Path(__file__).resolve().parent / "audio-tools" / "indic-hi"
RATE = 16000
CONSONANTS = (
    "कख", "गघ", "चछ", "जझ", "टठतथ", "डढदध", "णन", "पफ", "बभव", "म",
    "य", "रऋृ", "ल", "शषस", "ह",
)
GROUP = {letter: i for i, letters in enumerate(CONSONANTS) for letter in letters}
SOUNDS = {letter: chr(65 + i) for i, letters in enumerate(
    CONSONANTS + ("आा", "इईिी", "उऊुू", "एऐेै", "ओऔोौ")
) for letter in letters}
CHANTS = ("सियावर रामचंद्र", "शंकर", "जय जय सियाराम जय जय हनुमान")


def mono_samples(np, window):
    samples = np.frombuffer(window.pcm, dtype="<i2").astype("float32") / 32768
    if window.channels > 1:
        samples = samples.reshape(-1, window.channels).mean(axis=1)
    if window.rate != RATE:
        ratio = window.rate / RATE
        width = round(ratio)
        if width > 1:
            samples = np.convolve(samples, np.full(width, 1 / width, dtype="float32"), mode="same")
        positions = np.arange(int(len(samples) / ratio)) * ratio
        samples = np.interp(positions, np.arange(len(samples)), samples).astype("float32")
    return samples


@lru_cache(maxsize=512)
def consonants(text):
    return tuple(GROUP[ch] for ch in text if ch in GROUP)


@lru_cache(maxsize=256)
def sounds(text):
    return "".join(SOUNDS[ch] for ch in text if ch in SOUNDS)


def distinct_opening(heard, following, rivals):
    """Use vowels only as corroboration for a short, otherwise exact opening."""
    opening = sounds(following)[:5]
    if len(opening) != 5 or sum(ord(ch) - 65 < len(CONSONANTS) for ch in opening) < 3:
        return False
    # Allow a little trailing audio, but never trigger on old words in the window.
    return opening in sounds(heard)[-8:] and not any(opening in sounds(text) for text in rivals)


def alignment_endpoints(evidence, target):
    """Score the most recent acoustic suffix at each position in a printed block.

    Allow an unmatched sound in either sequence, e.g. at a sung vowel or a
    repeated syllable. Every candidate competes on the same incoming frames.
    """
    previous = [0.0] * (len(target) + 1)
    for probabilities in evidence:
        current = [0.0]
        for i, group in enumerate(target):
            reward = 2.0 * probabilities[group] - 1.0
            current.append(max(0.0, previous[i] + reward, previous[i+1] - 0.8, current[i] - 0.8))
        previous = current
    return previous


def alignment_score(evidence, target):
    return max(alignment_endpoints(evidence, target))


def chaupai_ending(matcher, index, evidence, text, endpoints, scores):
    """Only accept a distinct match at the very end of the active block."""
    passage_id = matcher.ids[index]
    if matcher.steps[passage_id]["form"] != "चौपाई" or len(text) < 5 or len(evidence) < 5:
        return None
    # Exclude incomplete endings. If a breath obscures the penultimate
    # consonant, require more support from the preceding phrase.
    if evidence[-1][text[-1]] < 0.65:
        return None
    threshold = 4.0 if evidence[-2][text[-2]] >= 0.65 else 4.75
    ending = endpoints[-1]
    if ending < threshold:
        return None
    rival = max(max(endpoints[:-1]), max(scores.values()))
    if ending - rival < 1.45:
        return None
    return Match(passage_id, matcher.ids[index + 1], round(ending, 3), round(rival, 3), None, "chaupai_end")


def edge_score(evidence, target):
    """Compare from a fixed boundary, consuming every observed sound in order."""
    previous = [-0.85 * i for i in range(len(target) + 1)]
    for peak in evidence:
        # Breath between sung syllables often produces an extra aspirate.
        skip = 0.35 if peak[GROUP["ह"]] > 0.5 else 0.85
        current = [previous[0] - skip]
        for i, group in enumerate(target):
            p = peak[group]
            reward = 0.5 + 0.5 * p if p >= 0.45 and p == max(peak) else -0.85
            current.append(max(previous[i] + reward, previous[i+1] - skip, current[i] - 0.85))
        previous = current
    return max(previous)


def opening_score(evidence, text):
    # A medial r in a consonant cluster may disappear in sung pronunciation.
    full = edge_score(evidence, consonants(text)[:8])
    if "्र" in text[:14]:
        full = max(full, edge_score(evidence, consonants(text.replace("्र", ""))[:8]) - 0.1)
    return full


def boundary_score(evidence, current, following, rivals):
    """Require a distinctive opening plus support from the previous ending.

    Only a confirmed opening can skip the short delay for an ending alone.
    Compare alternative openings including a repeat.
    """
    best = 0.0
    for split in range(len(evidence) - 1):
        opening = opening_score(evidence[split:], following)
        if opening < 1.35:
            continue
        ending = min(2.55, edge_score(evidence[:split][::-1], current[-7:][::-1])) if split else 0
        if ending < 0.75:
            ending = 0
        if ending + opening < (3.7 if ending else 4.35):
            continue
        if any(opening_score(evidence[split:], rival) > opening - 1.0 for rival in rivals):
            continue
        best = max(best, ending + opening)
    return best


def voice_onset(np, window):
    """Return the 20 ms onset bin after a sufficiently quiet lead-in."""
    if window is None or window.duration < 1.1:
        return None
    pcm = np.frombuffer(window.pcm, dtype="<i2")
    size = max(1, round(window.rate / 50)) * window.channels
    frames = pcm[:len(pcm)//size * size].reshape(-1, size).astype("float32")
    power = (frames ** 2).mean(axis=1)
    if len(power) <= 18:
        return None
    floor = float(power[:18].mean())
    if power[18:].mean() < max(QUIET_RMS ** 2, 12 * floor):
        return None
    loud = power > max(QUIET_RMS ** 2, 8 * floor)
    onsets = np.flatnonzero(loud[:-2] & loud[1:-1] & loud[2:])
    return int(onsets[0]) if len(onsets) and onsets[0] >= 17 else None


def resumed_opening(np, window, starts, evidence, following, rivals):
    """After a quiet lead-in the previous verse ending is inaudible.

    Use a new onset only if the opening beats *all* nearby openings. Later
    checks still compare it with interior words, including repeated phrases.
    Never use elapsed silence itself as evidence of a change of passage.
    """
    onset = voice_onset(np, window)
    if onset is None or window.duration - onset / 50 < 0.7:
        return 0.0
    start = int(np.searchsorted(starts, onset - 4))
    fresh = evidence[start:]
    if len(fresh) < 4 or starts[start] > onset + 16:
        return 0.0
    score = opening_score(fresh, following)
    if score < 3.65 or any(opening_score(fresh, line) > score - 1.45 for line in rivals):
        return 0.0
    return score


class HindiAlignment:
    name = "IndicWav2Vec Hindi CTC"
    window_seconds = 1.9
    min_seconds = 0.8
    smooth_input = True

    def __init__(self, directory=MODEL_DIR):
        self.directory = directory
        self.session = None

    def check(self):
        if self.session is not None:
            return
        try:
            import numpy as np
            import onnxruntime as ort
            self.np = np
            vocab = json.loads((self.directory / "vocab.json").read_text(encoding="utf-8"))
            self.tokens = {value: key for key, value in vocab.items()}
            self.projection = np.zeros((len(vocab), len(CONSONANTS)), dtype="float32")
            for ch, group in GROUP.items():
                self.projection[vocab[ch], group] = 1
            options = ort.SessionOptions()
            options.intra_op_num_threads = min(8, os.cpu_count() or 4)
            options.inter_op_num_threads = 1
            self.session = ort.InferenceSession(str(self.directory / "model_quantized.onnx"),
                                               sess_options=options, providers=["CPUExecutionProvider"])
        except Exception as error:
            raise AudioError("Hindi alignment could not load. Check the audio setup in README.md.") from error

    def emissions(self, window):
        np = self.np
        samples = mono_samples(np, window)[-round(self.window_seconds * RATE):]
        # Mild high-frequency attenuation for noisy microphone inputs, without
        # suppressing the quiet consonants that distinguish a sung opening.
        if self.smooth_input:
            samples = np.convolve(samples, np.array([0.15, 0.70, 0.15], dtype="float32"), "same")
        samples = (samples - samples.mean()) / np.sqrt(samples.var() + 1e-7)
        try:
            return self.session.run(None, {"input_values": samples.reshape(1, -1)})[0][0]
        except Exception as error:
            raise AudioError("The local alignment model could not process this input.") from error

    def assess(self, matcher, passage_id, window):
        if matcher.availability(passage_id) != "ready" or window.duration < self.min_seconds:
            return None, False, ""
        return self.score_frames(matcher, passage_id, self.emissions(window), window=window)

    def stream(self):
        return AlignmentStream(self)

    def onset_delay(self, window):
        # A forward pass on a fraction of a syllable can tie up the CPU when
        # the first distinctive words arrive. Take a fresh window at ~1 s.
        onset = voice_onset(self.np, window)
        if onset is not None:
            voiced = window.duration - onset / 50
            if voiced < self.min_seconds:
                return 1.0 - voiced
        return 0

    def score_frames(self, matcher, passage_id, logits, *, require_boundary=False, window=None):
        if matcher.availability(passage_id) != "ready":
            return None, False, ""
        np = self.np
        probs = np.exp(logits - logits.max(axis=1, keepdims=True))
        probs /= probs.sum(axis=1, keepdims=True)
        groups = probs @ self.projection
        # Collapse sustained CTC peaks. The blank and vowel frames separate consonants.
        ids = probs.argmax(axis=1)
        peaks = np.flatnonzero((ids > 3) & (ids != np.r_[-1, ids[:-1]]))
        heard = "".join(self.tokens[i] for i in ids[peaks]).replace("|", " ").strip()
        active = groups.max(axis=1) >= 0.45
        groups_heard = np.where(active, groups.argmax(axis=1), -1)
        starts = np.flatnonzero(active & (groups_heard != np.r_[-1, groups_heard[:-1]]))
        stops = np.flatnonzero(active & (groups_heard != np.r_[groups_heard[1:], -1])) + 1
        if len(starts) < 4 or len(logits) - stops[-1] > 27:
            return None, False, heard
        evidence = [groups[a:b].max(axis=0).tolist() for a, b in zip(starts, stops)]
        index = matcher.indices[passage_id]
        nearby = matcher.nearby(index)
        lines = {i: "".join(matcher.verses[i]) for i in nearby}
        texts = {i: consonants(line) for i, line in lines.items()}
        current = alignment_endpoints(evidence, texts[index])
        scores = {i: alignment_score(evidence, text) for i, text in texts.items() if i != index}
        ending = chaupai_ending(matcher, index, evidence, texts[index], current, scores)
        scores[index] = max(current)
        target = scores.pop(index + 1)
        if target < 5.05:
            target = alignment_score(evidence, texts[index + 1][:16])
        other = max(scores.values())
        boundary = 0.0
        rivals = [lines[i] for i in scores if lines[i]]
        if matcher.steps[passage_id]["form"] == "दोहा":
            chants = ["".join(line) for line in DOHA_REFRAIN] + list(CHANTS)
            rivals.extend(chants)
            hold = max(alignment_score(evidence, consonants(line)) for line in chants)
            if hold >= 3.5 and hold > max(target, other):
                return None, True, heard
            other = max(other, hold)
        else:
            boundary = boundary_score(evidence, texts[index], lines[index + 1], rivals)
            if not boundary and not require_boundary:
                boundary = resumed_opening(np, window, starts, evidence, lines[index + 1], rivals)
        if require_boundary and not boundary:
            return ending, False, heard
        exact = distinct_opening(heard, lines[index + 1], rivals)
        target = max(target, boundary, 4.0 if exact else 0.0)
        # An interior match is much easier to find by chance than the exact
        # opening. Require another matching sound without boundary evidence.
        if target < (3.65 if boundary or exact else 4.8) or target - other < 1.45:
            return ending, False, heard
        return Match(passage_id, matcher.ids[index + 1], round(target, 3), round(other, 3),
                     words_used=None), False, heard


class AlignmentStream:
    """Keep one previous CTC output per uninterrupted manual position.

    A clipped word at the left edge of a short window can obscure the ending.
    Combine the interior of the preceding window with the new audio once,
    without transcribing a second time or counting overlap twice.
    """

    def __init__(self, model):
        self.model = model
        self.previous = None

    def assess(self, matcher, passage_id, window):
        if matcher.availability(passage_id) != "ready" or window.duration < self.model.min_seconds:
            self.previous = None
            return None, False, ""
        current = self.model.emissions(window)
        old = self.previous
        self.previous = (passage_id, window.start, window.end, current)
        direct = self.model.score_frames(matcher, passage_id, current, window=window)
        if (direct[0] or direct[1] or not old or old[0] != passage_id or
                matcher.steps[passage_id]["form"] == "दोहा" or window.duration < 1.8):
            return direct
        _, start, end, frames = old
        # CTC emits 50 frames per second. Use a single shared cut 0.8 s into
        # the new window. Keep a margin from the ends of both batches.
        cut = round((window.start - start) * 50) + 40
        if not (0.25 <= window.end - end <= 0.95 and 40 < cut < len(frames) - 4):
            return direct
        stitched = self.model.np.vstack((frames[:cut], current[40:]))
        match, _, _ = self.model.score_frames(matcher, passage_id, stitched, require_boundary=True)
        return (match, False, direct[2]) if match else direct
