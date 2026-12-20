"""Replay a marked rehearsal at recording speed through a local recognizer."""

import argparse
import bisect
import json
import math
import platform
import statistics
import sys
import time
import wave
from array import array
from dataclasses import asdict
from pathlib import Path

from alignment import HindiAlignment
from rehearsal_player import RECORDING, RecordingMatch
from recording_marks import INTERVAL_TYPES, level_pattern, load_marks, same_pattern, sha256
from audio_input import break_audio, carry_rhythm
from audio_input import AudioError, AudioWindow, WHISPER_PORT, WhisperCpp, assess_window, is_quiet, new_stream, write_event
from audio_input import continuing_voice, publication_wait
from audio_sync import HOP_SECONDS, MAX_RESULT_AGE, WINDOW_SECONDS, Matcher, passage_words


ROOT = Path(__file__).resolve().parent


def rehearsal_benchmark(total, on_time, false, intervals):
    """A score for the marked test only. This never enables automatic TV moves."""
    if not total:
        return "incomplete: no audio-eligible transitions"
    if on_time < 0.95 * total or false:
        return "no-go"
    if not (intervals["pause"] and intervals["repeat"]):
        return "incomplete: no checked pause or repeat"
    return "go"


class ReplayTrial:
    """Simulate an operator accepting correct suggestions and correcting missed ones."""

    def __init__(self, marks, intervals, matcher):
        self.marks = marks
        self.times = [mark["at_s"] for mark in marks]
        self.intervals = intervals
        self.matcher = matcher
        self.manual_transitions = {
            i for i, mark in enumerate(marks[:-1], start=1)
            if matcher.availability(mark["passage_id"]) != "ready"
        }
        self.anchor = 0
        self.since = self.times[0]
        self.last_match = None
        self.delays = {}
        self.false = 0
        self.early = 0
        self.distant = 0
        self.false_during = dict.fromkeys(INTERVAL_TYPES, 0)

    @property
    def current(self):
        return self.marks[self.anchor]["passage_id"]

    def truth_at(self, now):
        return bisect.bisect_right(self.times, now) - 1

    def reset(self, anchor, now):
        self.anchor = anchor
        self.since = now
        self.last_match = None

    def catch_up(self, now, log):
        truth = self.truth_at(now)
        manual = truth in self.manual_transitions
        anchor = truth if manual else truth - 1
        if anchor > self.anchor:
            self.reset(anchor, now)
            event = "manual_only_transition" if manual else "simulated_manual_correction"
            write_event(log, event=event, at_s=now, passage_id=self.current)

    def observe(self, match, now, window, elapsed, log):
        if match is None:
            self.last_match = None
            return
        if self.last_match == match.passage_id:
            return
        self.last_match = match.passage_id
        truth = self.truth_at(now)
        kinds = sorted({i["kind"] for i in self.intervals
                        if any(i["start_s"] <= t < i["end_s"] for t in (window.end, now))})
        distance = self.matcher.indices[match.passage_id] - self.matcher.indices[self.current]
        # A completed चौपाई may be heard just before the marked change.
        # Count it only if the delayed proposal actually lands in the next block.
        timely_audio = match.cue in ("chaupai_end", "paced_end", "timed_end", "estimated") or window.end >= self.times[truth]
        correct = (truth == self.anchor + 1 and distance == 1 and timely_audio and
                   truth not in self.manual_transitions and
                   match.passage_id == self.marks[truth]["passage_id"] and not kinds)
        delay = None
        if correct:
            delay = now - self.times[truth]
            self.delays[truth] = delay
            self.reset(truth, now)
        else:
            self.false += 1
            self.early += int(truth == self.anchor and distance == 1)
            self.distant += int(distance != 1)
            for kind in kinds:
                self.false_during[kind] += 1
        write_event(log, event="proposal", at_s=now, window_start_s=window.start, window_end_s=window.end,
                    inference_ms=elapsed * 1000, correct=correct, delay_s=delay, intervals=kinds, **asdict(match))

    def report(self, split, infer_times):
        manual = len(self.manual_transitions)
        total = len(self.marks) - 1 - manual
        delays = sorted(self.delays.values())
        on_time = sum(delay <= 2 for delay in delays)
        intervals = {kind: sum(i["kind"] == kind for i in self.intervals) for kind in INTERVAL_TYPES}
        rate = on_time / total if total else None
        if split == "fixture":
            outcome = "fixture only"
        elif split == "stress":
            outcome = "modified audio only"
        elif split == "tuning":
            outcome = "tuning only" if total else "hold check only"
        else:
            outcome = rehearsal_benchmark(total, on_time, self.false, intervals)
        return {
            "transitions": total, "manual_only_transitions": manual,
            "within_2s": on_time, "within_2s_percent": round(100 * rate, 2) if rate is not None else None,
            "missed_2s": total - on_time, "late": len(delays) - on_time,
            "never_proposed_in_transition": total - len(delays),
            "false_advances": self.false, "false_during": self.false_during, "distant_advances": self.distant,
            "early_advances": self.early, "within_500ms": sum(d <= .5 for d in delays),
            "marked_intervals": intervals,
            "delay_s_median": round(statistics.median(delays), 3) if delays else None,
            "delay_s_p95": round(delays[math.ceil(0.95 * len(delays)) - 1], 3) if delays else None,
            "inference_ms_median": round(statistics.median(infer_times) * 1000, 1) if infer_times else None,
            "benchmark": outcome,
        }


def replay(recording, marks_path, log_path, matcher, recognizer, split,
           clock=time.perf_counter, sleep=time.sleep, model=None, fixed_hops=False,
           progress=None):
    with wave.open(str(recording), "rb") as sound:
        rate, channels = sound.getframerate(), sound.getnchannels()
        if sound.getsampwidth() != 2 or channels not in (1, 2):
            raise ValueError("Use a mono or stereo 16-bit PCM WAV. See the conversion command in the setup guide.")
        duration = sound.getnframes() / rate
        reader, marks, intervals = load_marks(marks_path, recording, duration, matcher)
        if split == "evaluation":
            metadata = json.loads(marks_path.read_text(encoding="utf-8-sig"))
            if (isinstance(recognizer, RecordingMatch) or metadata.get("split") != "evaluation" or
                    metadata.get("confirmed") is not True or metadata.get("source", "manual") != "manual" or
                    any(mark.get("source") == "draft" for mark in marks) or
                    (RECORDING.is_file() and same_pattern(level_pattern(recording), level_pattern(RECORDING)))):
                raise ValueError("Choose an independent, manually marked recording for evaluation.")
        trial = ReplayTrial(marks, intervals, matcher)
        infer_times = []
        width = getattr(recognizer, "window_seconds", WINDOW_SECONDS)
        hop = HOP_SECONDS if fixed_hops else getattr(recognizer, "hop_seconds", HOP_SECONDS)
        recognizer.check()
        stream_since = None
        learned_at, recent = None, ()
        with log_path.open("x", encoding="utf-8") as log:
            write_event(log, event="run", split=split, reader=reader, recognizer=recognizer.name,
                        model=model, recording=recording.name, marks=marks_path.name, duration_s=duration,
                        machine=platform.node(), window_s=width, hop_s=hop,
                        scheduling="fixed" if fixed_hops else "latest")
            origin = clock() - trial.since
            scheduled = min(duration, trial.since + hop)
            while True:
                sleep(max(0, scheduled - (clock() - origin)))
                now = clock() - origin
                if progress is not None:
                    progress(min(1.0, now / duration))
                # Live capture takes the freshest input whenever inference finishes.
                # Keep the old grid available for comparison with archived runs.
                if fixed_hops:
                    end = min(duration, scheduled + HOP_SECONDS * max(0, math.floor((now - scheduled) / HOP_SECONDS)))
                else:
                    end = min(duration, max(scheduled, now))
                trial.catch_up(now, log)
                anchor_since = trial.since
                first = math.ceil(max(anchor_since, end - width) * rate)
                last = min(sound.getnframes(), round(end * rate))
                if last > first:
                    sound.setpos(first)
                    window = AudioWindow(sound.readframes(last - first), rate, channels, last / rate)
                    if window.duration >= 0.25 and matcher.availability(trial.current) == "ready":
                        process_at = clock()
                        quiet = is_quiet(recognizer, window, window.level())
                        if not quiet and not fixed_hops and end < duration and hasattr(recognizer, "onset_delay"):
                            delay = recognizer.onset_delay(window)
                            if delay:
                                if stream_since != anchor_since or not break_audio(stream):
                                    stream_since = None
                                trial.observe(None, now, window, 0, log)
                                scheduled = min(duration, end + min(hop, delay))
                                write_event(log, event="building_onset", at_s=now, end_s=end, next_s=scheduled)
                                continue
                        if stream_since != anchor_since:
                            stream = new_stream(recognizer, recent if learned_at == anchor_since else ())
                            learned_at = None
                            stream_since = anchor_since
                        match, refrain, heard = (None, False, "") if quiet else assess_window(
                            stream, matcher, trial.current, window)
                        infer_time = clock() - process_at
                        wait = publication_wait(match, clock() - origin - window.end)
                        if wait:
                            sleep(wait)
                        if match and match.cue in ("paced_end","timed_end"):
                            latest = min(sound.getnframes(), int((clock() - origin)*rate))
                            first_fresh = max(last, latest - round(.32*rate))
                            sound.setpos(first_fresh)
                            fresh = AudioWindow(sound.readframes(latest-first_fresh), rate, channels, latest/rate)
                            if not continuing_voice(window, fresh):
                                match = None
                                stream_since = None
                        if not quiet and window.duration >= getattr(recognizer, "min_seconds", 0):
                            infer_times.append(infer_time)
                        now = clock() - origin
                        trial.catch_up(now, log)
                        stale = trial.since != anchor_since or now - window.end > MAX_RESULT_AGE
                        if stale or (quiet and not break_audio(stream,window.end)):
                            stream_since = None
                        write_event(log, event="window", at_s=now, start_s=window.start, end_s=window.end,
                                    quiet=quiet, recognized=heard, stale=stale, refrain=refrain,
                                    progress=getattr(stream, "progress", None) if not quiet else None,
                                    estimated_end_s=getattr(getattr(stream,"timing",None),"due",None),
                                    ending=getattr(stream, "ending", False) if not quiet else False,
                                    inference_ms=infer_time * 1000)
                        if not stale:
                            before = trial.current
                            if (not match and not refrain and stream_since==anchor_since
                                    and hasattr(stream,"estimate")):
                                match = stream.estimate(matcher,before,now)
                            trial.observe(match, now, window, infer_time, log)
                            if trial.current != before:
                                recent = carry_rhythm(stream, matcher, before, trial.current)
                                learned_at = trial.since
                if end >= duration:
                    break
                scheduled = min(duration, end + hop)
            report = trial.report(split, infer_times)
            write_event(log, event="report", **report)
            return report


class FixtureClock:
    def __init__(self):
        self.seconds = 0.0

    def now(self):
        return self.seconds

    def sleep(self, elapsed):
        self.seconds += elapsed


class FixtureRecognizer:
    name = "scripted transcript over synthetic tones"

    def __init__(self, phrases, clock):
        self.phrases = phrases
        self.clock = clock

    def check(self):
        pass

    def recognize(self, window):
        self.clock.sleep(0.12)
        return " ".join(word for at, word in self.phrases if window.start <= at <= window.end)


def make_fixture(directory, matcher):
    directory.mkdir(parents=True, exist_ok=True)
    recording = directory / "fixture.wav"
    mark_path = directory / "fixture.marks.json"
    log_path = directory / "fixture.replay.jsonl"
    if any(path.exists() for path in (recording, mark_path, log_path)):
        raise ValueError("Choose a fresh output directory for the fixture.")
    steps = [matcher.steps[passage_id] for passage_id in matcher.ids[15:20]]
    marks = [{"at_s": at, "passage_id": step["id"]} for step, at in zip(steps, (0, 3, 8, 11, 14))]
    intervals = [{"kind": "pause", "start_s": 5, "end_s": 6},
                 {"kind": "repeat", "start_s": 6, "end_s": 8},
                 {"kind": "handover", "start_s": 13, "end_s": 14}]
    phrases = []
    for step, at in [(step, mark["at_s"]) for step, mark in zip(steps, marks)] + [(steps[1], 6)]:
        phrases.extend((at + 0.15 + i * 0.18, word) for i, word in enumerate(passage_words(step)[:8]))
    phrases.sort()
    rate = 16000
    pcm = array("h", [0]) * (rate * 17)
    tone = array("h", (int(1800 * math.sin(n * 2 * math.pi * 220 / rate)) for n in range(rate // 6)))
    for at, _ in phrases:
        offset = round(rate * (at - 0.08))
        pcm[offset:offset + len(tone)] = tone
    with wave.open(str(recording), "wb") as file:
        file.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        file.writeframes(pcm.tobytes())
    mark_path.write_text(json.dumps({
        "schema": 1, "reader": "synthetic fixture", "audio_sha256": sha256(recording),
        "marks": marks, "intervals": intervals,
    }, indent=2) + "\n", encoding="utf-8")
    return recording, mark_path, log_path, phrases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fixture = commands.add_parser("fixture", help="run the scripted-transcript fixture using simulated time")
    fixture.add_argument("--out", type=Path, required=True)
    run = commands.add_parser("run", help="replay a marked PCM WAV with a local recognizer")
    run.add_argument("recording", type=Path)
    run.add_argument("marks", type=Path)
    run.add_argument("--log", type=Path, required=True)
    run.add_argument("--split", choices=("tuning", "evaluation"), required=True)
    run.add_argument("--whisper-port", type=int, default=WHISPER_PORT)
    run.add_argument("--engine", choices=("alignment", "paced", "recording", "whisper"), default="whisper")
    run.add_argument("--model-label", help="model and settings used for this run")
    run.add_argument("--fixed-hops", action="store_true", help="use the original V2.0 replay timing grid")
    args = parser.parse_args()
    source = json.loads((ROOT / "passages.json").read_text(encoding="utf-8"))
    matcher = Matcher(sorted(source["passages"], key=lambda step: step["order"]))
    try:
        if args.command == "fixture":
            recording, marks, log, phrases = make_fixture(args.out, matcher)
            clock = FixtureClock()
            report = replay(recording, marks, log, matcher, FixtureRecognizer(phrases, clock),
                            "fixture", clock.now, clock.sleep)
        else:
            if args.engine == "recording" and args.split != "tuning":
                raise ValueError("Recording match reuses the reference. Choose --split tuning.")
            engine = {"alignment": HindiAlignment(), "recording": RecordingMatch(matcher),
                      "paced": HindiAlignment(prediction="paced"),
                      "whisper": WhisperCpp(args.whisper_port)}[args.engine]
            report = replay(args.recording, args.marks, args.log, matcher, engine,
                            args.split, model=args.model_label or engine.name, fixed_hops=args.fixed_hops)
    except (AudioError, EOFError, KeyError, OSError, TypeError, ValueError, wave.Error) as error:
        parser.exit(1, f"Replay could not finish. {error}\n")
    print(json.dumps(report, indent=2))
    if args.command == "fixture" and (report["missed_2s"] or report["false_advances"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
