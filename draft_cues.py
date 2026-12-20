"""Estimate passage starts for local review. These look ahead and cannot score live performance."""

import wave
from pathlib import Path

from alignment import CHANTS, HindiAlignment, RATE, consonants
from audio_input import AudioWindow
from audio_sync import DOHA_REFRAIN
from recording_marks import checked_time


def acoustic_peaks(model, sound, start, progress):
    """Stitch the central portions of overlapping CTC outputs in audio time."""
    np = model.np
    rate = sound.getframerate()
    frames = sound.getnframes()
    chunk, overlap = 8 * rate, rate
    begin = round(start * rate)
    for offset in range(begin, frames, chunk):
        low = max(begin, offset - overlap)
        high = min(offset + chunk + overlap, frames)
        if high - low < rate // 4:
            break
        progress((offset - begin) / (frames - begin))
        sound.setpos(low)
        window = AudioWindow(sound.readframes(high - low), rate, 1, high / rate)
        if window.level() == 0 and not any(window.pcm):
            continue
        logits = model.emissions(window)
        probs = np.exp(logits - logits.max(axis=1, keepdims=True))
        probs /= probs.sum(axis=1, keepdims=True)
        groups = probs @ model.projection
        active = groups.max(axis=1) > 0.40
        tokens = np.where(active, groups.argmax(axis=1), -1)
        starts = np.flatnonzero(active & (tokens != np.r_[-1, tokens[:-1]]))
        stops = np.flatnonzero(active & (tokens != np.r_[tokens[1:], -1])) + 1
        for first, last in zip(starts, stops):
            # The acoustic network emits one frame every 320 samples at 16 kHz.
            at = low / rate + (first * 320 + 200) / RATE
            if offset / rate <= at < (offset + chunk) / rate:
                yield float(at), groups[first:last].max(axis=0)


def best_path(np, observations, text, optional=()):
    """Align sounds monotonically from the selected anchor with a free final endpoint.

    Skipping heard sounds is cheap for chants and repetitions. Skipping book
    text costs more. Each row represents one acoustic peak. The running maximum
    permits gaps in the text without a quadratic search over gap lengths.
    """
    size = len(text)
    locations = np.arange(size + 1)
    penalty = locations * 0.57
    prior = -penalty
    codes = np.asarray(text, dtype=int)
    history = np.empty((len(observations), size + 1), dtype=np.int16)
    for i, (_, peak) in enumerate(observations):
        skip = prior - 0.24
        match = prior[:-1] + 2.1 * peak[codes] - 0.94
        used = np.r_[False, match > skip[1:]]
        scores = skip
        scores[1:] = np.maximum(match, skip[1:])
        adjusted = scores + penalty
        running = np.maximum.accumulate(adjusted)
        source = np.maximum.accumulate(np.where(adjusted == running, locations, 0))
        # A positive source consumes one book symbol. A negative one skips a peak.
        history[i] = np.where(used[source], source, -source)
        prior = running - penalty
        # A family may include any or none of the post-doha chants. Permit a
        # zero-cost bypass at each one, without advancing the passage index.
        for left, right in optional:
            if prior[left] > prior[right]:
                prior[right] = prior[left]
                history[i, right] = history[i, left]
    cursor = int(prior.argmax())
    hits = []
    for i in reversed(range(len(observations))):
        at, peak = observations[i]
        src = int(history[i, cursor])
        if src > 0:
            cursor = src - 1
            if peak[text[cursor]] >= 0.55:
                hits.append((cursor, at))
        else:
            cursor = -src
    return list(reversed(hits))


def assign_cues(np, observations, matcher, passage_id, start):
    """Stop on a weak or missing block. Leave uncertain timestamps for manual review."""
    first = matcher.indices[passage_id]
    text, blocks, optional = [], [], []
    for i in range(first, len(matcher.ids)):
        if i > first and not matcher.consecutive(matcher.ids[i-1], matcher.ids[i]):
            break
        if not matcher.enabled[i]:
            break
        symbols = consonants("".join(matcher.verses[i]))
        if not symbols:
            break
        blocks.append((matcher.ids[i], len(text), len(symbols)))
        text.extend(symbols)
        if matcher.steps[matcher.ids[i]]["form"] == "दोहा":
            for phrase in (*CHANTS, *("".join(words) for words in DOHA_REFRAIN)):
                left = len(text)
                text.extend(consonants(phrase))
                optional.append((left, len(text)))
    if not text:
        raise ValueError("Choose a starting चौपाई or दोहा with text.")
    cues = [{"passage_id": passage_id, "at_s": start, "source": "manual"}]
    hits = best_path(np, observations, text, optional)
    for block_id, base, width in blocks:
        found = [(k - base, at) for k, at in hits if base <= k < base + width]
        if len(found) < max(6, 0.57 * width):
            break
        if block_id == passage_id:
            continue
        early = [(k, t) for k, t in found if k < 10]
        if len(early) < 4 or early[0][0] > 3:
            break
        pos, onset = early[0]
        # Only extrapolate a few missed syllables. Never cross the previous mark.
        slope = (early[-1][1] - onset) / max(1, early[-1][0] - pos)
        estimate = round(onset - pos * min(0.35, max(0.12, slope)), 3)
        if estimate <= cues[-1]["at_s"] + 1:
            break
        cues.append({"passage_id": block_id, "at_s": estimate, "source": "draft"})
    return cues


def draft_cues(recording: Path, matcher, passage_id, start, progress=lambda fraction: None):
    with wave.open(str(recording), "rb") as sound:
        rate = sound.getframerate()
        if rate != RATE or sound.getnchannels() != 1 or sound.getsampwidth() != 2:
            raise ValueError("Drafts need a 16 kHz mono WAV. Import it in the rehearsal view.")
        duration = sound.getnframes() / rate
        checked_time(start, duration)
        if start >= duration or passage_id not in matcher.indices or not matcher.enabled[matcher.indices[passage_id]]:
            raise ValueError("Mark the start of a चौपाई or दोहा within the recording.")
        model = HindiAlignment()
        model.window_seconds = 10
        model.smooth_input = False
        model.check()
        peaks = list(acoustic_peaks(model, sound, start, progress))
    progress(0.98)
    return assign_cues(model.np, peaks, matcher, passage_id, start)
