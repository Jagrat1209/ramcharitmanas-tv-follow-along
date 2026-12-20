"""Probe the live Hindi matcher with artificial disturbances in a local take.

The default mode probes selected windows in memory. For an optional timed
stress test, create a temporary WAV in the log folder and remove it on exit.
Neither mode is independent evaluation. Supply a marked 16 kHz mono WAV.
"""

import argparse
import json
import tempfile
import wave
from collections import Counter
from pathlib import Path

from alignment import HindiAlignment, RATE
from audio_input import AudioWindow, QUIET_RMS
from audio_sync import Matcher
from recording_marks import load_marks, sha256
from rehearsal_player import RECORDING
from replay import replay


def probes(audio, marks, width, np):
    """Each eligible boundary supplies the same kinds of positive and negative cases."""
    length = round(width * RATE)
    rng = np.random.default_rng(1701)
    for current, following in zip(marks, marks[1:]):
        cut = round(following["at_s"] * RATE)
        # The final phrase starts at the last phrase cue when available.
        last_line = current.get("phrases_s", [max(current["at_s"], following["at_s"] - 4)])[-1]
        line = audio[round(last_line * RATE):cut]
        if len(line) < length or len(audio) - cut < length:
            continue
        anchor = current["passage_id"]
        level = np.sqrt(np.mean(line ** 2))
        noise = rng.standard_normal(length) * level / 10
        for silence in (0.4, width):
            paused = np.concatenate((line, np.zeros(round(silence * RATE))))[-length:]
            yield "pause", anchor, None, paused
        for at in (0.5, 1.2, width):
            repeated = np.concatenate((line, line[:round(at * RATE)]))[-length:]
            yield "repeat", anchor, None, repeated
        yield "noise alone", anchor, None, noise
        for delay in (0.8, 1.2, 1.6):
            end = cut + round(delay * RATE)
            clean = audio[end-length:end]
            yield "clean opening", anchor, following["passage_id"], clean
            yield "noisy opening", anchor, following["passage_id"], clean + noise


def disturbed_take(samples, marks, intervals, np, noisy=False):
    """Insert repeat and pause intervals at the ends of marked passages.

    Timing comes entirely from the source marks and the lengths of the inserts.
    A second profile overlays a delayed reflection and seeded background noise.
    """
    pieces, shifted, holds = [], [], []
    offset = 0
    shifts = []
    for i, mark in enumerate(marks):
        start = round(mark["at_s"] * RATE)
        end = round(marks[i+1]["at_s"] * RATE) if i+1 < len(marks) else len(samples)
        shifted.append({"passage_id": mark["passage_id"], "at_s": (start + offset) / RATE})
        pieces.append(samples[start if i else 0:end])
        if i + 1 == len(marks) or any(start < h["end_s"]*RATE and h["start_s"]*RATE < end
                                     for h in intervals):
            continue
        onset = end + offset
        if i % 2 == 0:
            insert = np.zeros(2 * RATE)
            kind = "pause"
        else:
            last_phrase = mark.get("phrases_s", [max(start/RATE, end/RATE - 4)])[-1]
            insert = samples[round(last_phrase*RATE):end]
            kind = "repeat"
        pieces.append(insert)
        holds.append({"kind": kind, "start_s": onset/RATE, "end_s": (onset+len(insert))/RATE})
        offset += len(insert)
        shifts.append((end, len(insert)))
    for interval in intervals:
        hold = {"kind": interval["kind"]}
        for point in ("start_s", "end_s"):
            frame = round(interval[point]*RATE)
            shift = sum(n for cut, n in shifts if cut < frame or (point == "start_s" and cut == frame))
            hold[point] = (frame + shift) / RATE
        holds.append(hold)
    joined = np.concatenate(pieces)
    if noisy:
        delay = round(0.065 * RATE)
        reflected = np.pad(joined[:-delay], (delay, 0))
        noise = np.random.default_rng(1701).standard_normal(len(joined))
        rms = float(np.sqrt(np.mean(joined ** 2)))
        joined = 0.7 * (joined + 0.20 * reflected + noise * rms / 10)
    return np.clip(joined, -32768, 32767).astype("<i2"), shifted, holds


def stress_replay(matcher, samples, marks, intervals, log, noisy, np):
    pcm, times, holds = disturbed_take(samples, marks, intervals, np, noisy)
    with tempfile.TemporaryDirectory(dir=log.parent, prefix="stress-") as work:
        wav = Path(work) / "artificial.wav"
        cue_file = wav.with_suffix(".marks.json")
        with wave.open(str(wav), "wb") as output:
            output.setparams((1, 2, RATE, len(pcm), "NONE", "not compressed"))
            output.writeframes(pcm.tobytes())
        cue_file.write_text(json.dumps({
            "schema": 1, "reader": "modified source audio", "marks": times, "intervals": holds,
            "audio_sha256": sha256(wav), "split": "tuning",
        }), encoding="utf-8")
        label = "synthetic pauses and repeats" + (" with synthetic noise and echo" if noisy else "")
        report = replay(wav, cue_file, log, matcher, HindiAlignment(), "stress", model=label)
        print(json.dumps({"scenario": label, "report": report}, indent=2))
        return int(report["false_advances"] > 0)


def main():
    import numpy as np
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", nargs="?", type=Path, default=RECORDING)
    parser.add_argument("--marks", type=Path)
    parser.add_argument("--stress-log", type=Path, help="run a paced, modified take and write a fresh log")
    parser.add_argument("--noise", action="store_true", help="add seeded noise and a reflection to the timed test")
    args = parser.parse_args()
    steps = json.loads(Path(__file__).with_name("passages.json").read_text(encoding="utf-8"))["passages"]
    matcher = Matcher(sorted(steps, key=lambda step: step["order"]))
    with wave.open(str(args.wav), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (RATE, 1, 2):
            parser.error("Use 16 kHz mono 16-bit PCM.")
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype(float)
    _, marks, intervals = load_marks(args.marks or args.wav.with_suffix(".marks.json"),
                                     args.wav, len(samples) / RATE, matcher)
    if args.stress_log:
        return stress_replay(matcher, samples, marks, intervals, args.stress_log, args.noise, np)
    if args.noise:
        parser.error("--noise requires --stress-log")
    engine = HindiAlignment()
    engine.check()
    totals, correct, false = Counter(), Counter(), Counter()
    for kind, anchor, expected, raw in probes(samples, marks, engine.window_seconds, np):
        if matcher.availability(anchor) != "ready":
            continue
        pcm = np.clip(raw, -32768, 32767).astype("<i2").tobytes()
        window = AudioWindow(pcm, RATE, 1, engine.window_seconds)
        match = engine.assess(matcher, anchor, window)[0] if window.level() >= QUIET_RMS else None
        totals[kind] += 1
        correct[kind] += int((match.passage_id if match else None) == expected)
        false[kind] += int(match is not None and match.passage_id != expected)
    if not totals:
        parser.error("No eligible boundaries with enough surrounding audio.")
    print(json.dumps({kind: {"windows": totals[kind], "correct": correct[kind],
                            "false_proposals": false[kind]} for kind in totals}, indent=2))
    return int(any(false.values()))


if __name__ == "__main__":
    raise SystemExit(main())
