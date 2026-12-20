"""Cue-centred sound experiment. This deliberately uses marks, never a live score."""
import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from audio_input import AudioWindow
from audio_sync import Matcher
from alignment import HindiAlignment, RATE, consonants, alignment_score
from recording_marks import load_marks


def split_percussion(x):
    # Downweight short broadband transients relative to sustained vocal harmonics.
    # Use only sound up to the same cut as the comparison. Keep some consonant noise.
    size, hop = 1024, 256
    samples = np.pad(x, (size, size))
    view = np.lib.stride_tricks.sliding_window_view
    win = np.hanning(size)
    spec = np.fft.rfft(view(samples, size)[::hop] * win)
    magnitude = np.abs(spec)
    harmonic = np.median(view(np.pad(magnitude, ((5,5),(0,0)), mode="edge"), 11, axis=0), axis=2)
    drums = np.median(view(np.pad(magnitude, ((0,0),(8,8)), mode="edge"), 17, axis=1), axis=2)
    mask = .22 + .78 * harmonic**2 / (harmonic**2 + drums**2 + 1e-7)
    mask[:, :10] *= .15
    frames = np.fft.irfft(spec * mask) * win / 1.5
    y = np.zeros_like(samples, dtype=float)
    for i, frame in enumerate(frames):
        y[i*hop:i*hop + size] += frame
    return np.clip(y[size:-size], -32768, 32767).astype("<i2")


def run(model, matcher, base, destination):
    path = base.with_suffix(".wav")
    with wave.open(str(path)) as wav:
        samples = np.frombuffer(wav.readframes(wav.getnframes()), "<i2")
    _, marks, _ = load_marks(base.with_suffix(".marks.json"), path, len(samples)/RATE, matcher)
    for prev, nxt in zip(marks, marks[1:]):
        current = prev["passage_id"]
        if matcher.availability(current) != "ready":
            continue
        idx = matcher.indices[current]
        target = "".join(matcher.verses[idx+1])
        # One control entirely before the cue, one ending 1.4s into the opening.
        for offset in (-1.4, 1.4):
            end = nxt["at_s"] + offset
            stop = round(end * RATE)
            for mode, width in (("default",1.6), ("context",3.6), ("filtered",3.6)):
                model.window_seconds = width
                x = samples[max(round(prev["at_s"]*RATE), stop-round(width*RATE)):stop]
                if mode == "filtered":
                    x = split_percussion(x)
                window = AudioWindow(x.tobytes(), RATE, 1, end)
                frame = model.emissions(window)
                heard, _, peaks = model.decode(frame)
                match, hold, _ = model.score_frames(matcher, current, frame, window=window)
                score = alignment_score(peaks, consonants(target)[:16])
                result = dict(clip=base.name, at=nxt["at_s"], offset=offset, mode=mode, heard=heard,
                              expected=target[:20], evidence=round(score,3), hold=hold,
                              opening=bool(match and match.cue=="next_block"), ending=bool(match and match.cue=="chaupai_end"))
                print(json.dumps(result, ensure_ascii=False), file=destination, flush=True)
    print(base.name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = json.loads((ROOT/"passages.json").read_bytes())["passages"]
    matcher = Matcher(sorted(data,key=lambda s:s["order"]))
    model = HindiAlignment()
    model.check()
    originals = ["previous-year/group","reader-a/first-doha","reader-b/grandmother"]
    with args.output.open("x", encoding="utf8") as dest:
        for clip in [HERE/p.name.split(".")[0] for p in sorted(HERE.glob("*.marks.json"))] + [
                ROOT/"rehearsal"/c for c in originals]:
            run(model, matcher, clip, dest)
