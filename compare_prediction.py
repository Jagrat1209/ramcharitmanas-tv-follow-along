"""Paired policy probe. Fixed input grid and simulated analysis, never a timed score."""
import argparse
import io
import json
import wave
from pathlib import Path

from alignment import HindiAlignment, RATE
from alignment_checks import disturbed_take
from audio_input import AudioWindow, break_audio, continuing_voice, is_quiet, publication_wait
from audio_sync import Matcher
from recording_marks import load_marks, sha256
from replay import ReplayTrial

ROOT = Path(__file__).resolve().parent
CLIPS = ("reader-a/first-doha", "reader-b/grandmother", "previous-year/group")


def inputs(matcher, np, clip):
    stress = clip == "stress"
    path = ROOT / "rehearsal" / ((CLIPS[0] if stress else clip) + ".wav")
    with wave.open(str(path)) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (RATE, 1, 2)
        samples = np.frombuffer(wav.readframes(wav.getnframes()), "<i2")
    _, marks, holds = load_marks(path.with_suffix(".marks.json"), path, len(samples)/RATE, matcher)
    if stress:
        samples, marks, holds = disturbed_take(samples.astype(float), marks, holds, np, True)
    return samples, marks, holds, sha256(path)


def windows(engine, samples):
    # A common grid prevents one early prediction from moving later analysis times.
    hop = int(.60 * RATE)
    width = round(engine.window_seconds * RATE)
    for end in range(width, len(samples) + 1, hop):
        yield AudioWindow(samples[end-width:end].tobytes(), RATE, 1, end/RATE)


def generate(directory, matcher):
    import numpy as np
    engine = HindiAlignment()
    engine.check()
    directory.mkdir(exist_ok=False)
    for clip in (*CLIPS, "stress"):
        samples, _, _, digest = inputs(matcher, np, clip)
        data = np.stack([engine.emissions(w) for w in windows(engine, samples)])
        np.savez(directory / Path(clip).name, frames=data, digest=digest, width=engine.window_seconds)
        print(clip, len(data), flush=True)


def score(directory, matcher, clip, policy, trace):
    import numpy as np
    samples, marks, holds, digest = inputs(matcher, np, clip)
    engine = HindiAlignment()
    engine.np = np
    engine.prediction = policy
    engine.prepare_vocabulary(np)
    trial = ReplayTrial(marks, holds, matcher)
    with np.load(directory / (Path(clip).name + ".npz")) as archive:
        assert str(archive["digest"]) == digest and float(archive["width"]) == engine.window_seconds
        frames = archive["frames"]
    stream = None
    log = io.StringIO()
    for window, frame in zip(windows(engine, samples), frames):
        trial.catch_up(window.end, log)
        if window.start < trial.since:
            stream = None
            continue
        if is_quiet(engine, window, window.level()):
            if not break_audio(stream,window.end):
                stream = None
            continue
        if stream is None:
            stream = engine.stream()
        engine.emissions = lambda _: frame
        match, hold, heard = stream.assess(matcher, trial.current, window)
        if trace:
            print(round(window.end, 2), trial.current, stream.progress, "end" if stream.ending else "-",
                  match.cue if match else ("hold" if hold else "-"), heard)
        at = window.end + .55 + publication_wait(match, .55)
        if match and match.cue in ("paced_end","timed_end"):
            last = min(len(samples), int(at*RATE))
            fresh = AudioWindow(samples[last-round(.32*RATE):last].tobytes(), RATE, 1, last/RATE)
            if not continuing_voice(window, fresh):
                stream, match = None, None
        before = trial.anchor
        trial.catch_up(at, log)
        if before == trial.anchor:
            trial.observe(match, at, window, .55, log)
        if trial.anchor != before:
            stream = None
    report = trial.report("stress" if clip == "stress" else "tuning", [])
    events = [json.loads(line) for line in log.getvalue().splitlines()]
    return dict(clip=clip, prediction=policy, report=report, events=events)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    steps = json.loads((ROOT/"passages.json").read_text("utf8"))["passages"]
    matcher = Matcher(sorted(steps, key=lambda s:s["order"]))
    if args.generate:
        generate(args.directory, matcher)
    else:
        results = []
        for clip in (*CLIPS, "stress"):
            if not (args.directory/(Path(clip).name+".npz")).exists():
                continue
            for policy in ("off", "ending", "guarded", "paced", "alternating"):
                result = score(args.directory, matcher, clip, policy, args.trace and policy=="guarded")
                results.append(result)
                r = result["report"]
                print(clip, policy, r["within_2s"], r["false_advances"], r["delay_s_median"],
                      [(round(e["at_s"],2),e.get("cue"),e.get("correct")) for e in result["events"]])
        if args.out:
            with args.out.open("x", encoding="utf8") as file:
                json.dump(results, file, indent=2)
