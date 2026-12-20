"""Run the real live tracker on a recording, as if it were a microphone, and score it.

Test tool. Feeds a 16 kHz mono WAV in real time through the same LiveSuggest
loop, Hindi model, Auto moves and TV highlight that the event uses, then
compares what the TV showed with the timings in a truth file made by
tools/tts_take.py.

    .venv-audio/bin/python -X utf8 tools/live_check.py rehearsal/tts/clean.wav \
        rehearsal/tts/clean.truth.json --mode balanced [--no-fallback] [--out result.json]

A simulated operator presses Next if Auto has not moved 6 s after the next
passage began, and Previous if Auto moved early. Those corrections are counted.
"""

import argparse
import json
import statistics
import sys
import tempfile
import threading
import time
import wave
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import paath  # noqa: E402
import live_suggest  # noqa: E402
from alignment import EVENT_MODES, consonants  # noqa: E402
from audio_input import AudioWindow  # noqa: E402
from audio_sync import PRINTED_NUMBER, PRINTED_PREFIX, words  # noqa: E402

CHUNK = 0.04
OPERATOR_LATE = 6.0
OPERATOR_EARLY = 3.0
REPEAT = 0.12  # same rule as the TV page


class FileMicrophone:
    """Stands in for live_suggest.Microphone, playing a WAV at real speed."""

    started = None

    def __init__(self, path, device, canceled):
        with wave.open(str(path)) as source:
            assert source.getframerate() == 16000 and source.getnchannels() == 1
            self.pcm = source.readframes(source.getnframes())
        self.rate, self.channels = 16000, 1
        self.canceled = canceled
        self.lock = threading.Lock()
        self.chunks = deque(maxlen=102)
        self.count = 0
        self.stop = threading.Event()
        FileMicrophone.started = self.started = time.monotonic()
        threading.Thread(target=self.play, daemon=True).start()

    def play(self):
        step = int(CHUNK * self.rate) * 2
        silence = bytes(step)
        offset, n = 0, 0
        while not (self.stop.is_set() or self.canceled.is_set()):
            due = self.started + (n + 1) * CHUNK
            time.sleep(max(0, due - time.monotonic()))
            data = self.pcm[offset:offset + step] or silence
            data = data + bytes(step - len(data))
            with self.lock:
                self.chunks.append((self.started + n * CHUNK, self.started + (n + 1) * CHUNK, data))
                self.count += 1
            offset += step
            n += 1

    def interrupted(self, end):
        return False

    take_new = live_suggest.Microphone.take_new

    def window(self, since):
        with self.lock:
            latest = self.chunks[-1][1] if self.chunks else self.started
            chunks = [chunk for start, _, chunk in self.chunks if start >= since]
        return AudioWindow(b"".join(chunks), self.rate, self.channels, latest)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stop.set()


def truth_segments(truth, steps):
    """Return [(start_s, end_s, passage_index, fraction_start, fraction_end)]."""
    segments = []
    by_id = {step["id"]: step for step in steps}
    for k, entry in enumerate(truth["passages"]):
        step = by_id[entry["passage_id"]]
        counts = [sum(len(consonants(w)) for w in words(PRINTED_NUMBER.sub("", PRINTED_PREFIX.sub("", line))))
                  for line in step["lines"]]
        total, done = sum(counts), 0
        line_spans = []
        for line, count in zip(entry["lines"], counts):
            line_spans.append((done / total, (done + count) / total))
            segments.append((line["start_s"], line["end_s"], k, done / total, (done + count) / total))
            done += count
        for event in truth["events"]:
            if event["kind"] == "repeat" and event["passage_id"] == entry["passage_id"]:
                segments.append((event["start_s"], event["end_s"], k, *line_spans[-1]))
    return sorted(segments)


def truth_at(segments, t):
    """Passage index and fraction the singers have reached at time t."""
    passage, fraction = 0, 0.0
    for start, end, k, f0, f1 in segments:
        if t < start:
            break
        passage = k
        fraction = f1 if t >= end else f0 + (f1 - f0) * (t - start) / (end - start)
    return passage, fraction


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("wav", type=Path)
    parser.add_argument("truth", type=Path)
    parser.add_argument("--mode", default="balanced", choices=EVENT_MODES)
    parser.add_argument("--no-fallback", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    truth = json.loads(args.truth.read_text(encoding="utf-8"))
    ids = [entry["passage_id"] for entry in truth["passages"]]
    recital = paath.Recital(Path(tempfile.mkdtemp()) / "position.json")
    segments = truth_segments(truth, recital.steps)
    starts = [entry["lines"][0]["start_s"] for entry in truth["passages"]]
    recital.suggest.microphone = lambda device, canceled: FileMicrophone(args.wav, device, canceled)
    recital.update({"action": "jump", "step_id": ids[0]})
    live = recital.suggest
    if args.no_fallback:
        live.timed_fallback = False
    recital.update_suggest({"action": "auto", "engine": args.mode, "device": 0,
                            "revision": live.revision, "instance": live.instance})

    while FileMicrophone.started is None:
        if live.status == "unavailable":
            raise SystemExit(f"Tracker stopped: {live.detail}")
        time.sleep(0.05)
    t0 = FileMicrophone.started

    moves, samples, operator = [], [], {"late": 0, "early": 0}
    shown, shown_id, behind_since, ahead_since = 0.0, None, None, None
    last_id = ids[0]
    end = truth["duration_s"] + 1.0
    while time.monotonic() - t0 < end:
        now = time.monotonic()
        t = now - t0
        state = recital.read(tv=True)
        current = state["current"]["id"]
        if current != last_id:
            moves.append({"t": round(t, 2), "from": last_id, "to": current, "by": "auto"})
            last_id = current
        tv_k = ids.index(current) if current in ids else -1
        true_k, true_f = truth_at(segments, t)

        # Simulated operator. Past the recording's last passage, Predictive
        # fallback may move on as singers normally would: leave it there.
        if tv_k == -1 or t > truth["passages"][-1]["lines"][-1]["end_s"] + 0.5:
            time.sleep(0.2)
            continue
        if tv_k < true_k and t - starts[true_k] > OPERATOR_LATE:
            recital.update({"action": "next"})
            operator["late"] += 1
            last_id = recital.read(tv=True)["current"]["id"]
            moves.append({"t": round(t, 2), "to": last_id, "by": "operator next"})
            continue
        ahead_since = (ahead_since or t) if tv_k > true_k else None
        if ahead_since and t - ahead_since > OPERATOR_EARLY:
            recital.update({"action": "previous"})
            operator["early"] += 1
            last_id = recital.read(tv=True)["current"]["id"]
            moves.append({"t": round(t, 2), "to": last_id, "by": "operator previous"})
            ahead_since = None
            continue

        # Same display rule as web/tv.js.
        reading = state["reading"]
        if reading and reading["step_id"] == current:
            if shown_id != current:
                shown, shown_id = 0.0, current
            want = reading["fraction"]
            if not reading["paused"] and reading["pace"]:
                want += reading["pace"] * min(max(0.0, reading["age"]), reading["hold_after"])
            want = min(1.0, want)
            shown = want if want < shown - REPEAT else max(shown, want)
            displayed = shown
        else:
            displayed = None
        samples.append({"t": round(t, 2), "tv": tv_k, "truth": true_k, "true_f": round(true_f, 3),
                        "shown": None if displayed is None else round(displayed, 3),
                        "status": live.status, "heard": None if not reading else reading["fraction"],
                        "paused": None if not reading else reading["paused"]})
        time.sleep(max(0, 0.2 - (time.monotonic() - now)))

    with recital.lock:
        live.stop()
    # Why Auto moved, from the tracker's own log.
    cues = []
    try:
        for line in live.log_path.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if event.get("event") == "auto_advance":
                cues.append({"at_s": round(event["at_s"], 1), "to": event["passage_id"], "cue": event.get("cue"),
                             "score": event.get("score"), "other": event.get("other_score")})
    except (OSError, ValueError):
        pass

    # Transitions.
    transitions = []
    for k in range(1, len(ids)):
        auto = next((m for m in moves if m["to"] == ids[k] and m["by"] == "auto"), None)
        transitions.append({"to": ids[k], "form": truth["passages"][k]["form"],
                            "delay_s": round(auto["t"] - starts[k], 2) if auto else None})
    delays = [x["delay_s"] for x in transitions if x["delay_s"] is not None]
    early = [d for d in delays if d < 0]
    jumps = [m for m in moves if m["by"] == "auto" and m.get("from") in ids and m["to"] in ids
             and ids.index(m["to"]) - ids.index(m["from"]) != 1]

    # Highlight, only while the TV shows the passage being sung.
    def in_event(t, kinds):
        return any(e["start_s"] <= t <= e["end_s"] + 1 for e in truth["events"] if e["kind"] in kinds)

    aligned = [s for s in samples if s["tv"] == s["truth"] and s["t"] >= starts[0]]
    lit = [s for s in aligned if s["shown"] is not None]
    errors = [s["shown"] - s["true_f"] for s in lit if not in_event(s["t"], ("repeat", "refrain", "extra"))]
    dropped = [s["shown"] - s["true_f"] for s in lit if in_event(s["t"], ("dropped",))]
    garbled = [s["shown"] - s["true_f"] for s in lit if in_event(s["t"], ("garbled",))]
    # Longest time the highlight stood still while the singers moved on.
    stuck, still_since, last_shown = 0.0, None, None
    for s in lit:
        moving = s["true_f"] < 0.98
        if last_shown is not None and s["shown"] <= last_shown + 1e-6 and moving and s["shown"] < s["true_f"]:
            still_since = still_since if still_since is not None else s["t"]
            stuck = max(stuck, s["t"] - still_since)
        else:
            still_since = None
        last_shown = s["shown"]
    extra_moves = [m for m in moves if m["by"] == "auto" and in_event(m["t"], ("extra", "refrain"))]

    def pct(values, test):
        return round(100 * sum(map(test, values)) / len(values), 1) if values else None

    result = {
        "wav": args.wav.name, "mode": args.mode, "fallback": not args.no_fallback,
        "events": [e["kind"] for e in truth["events"]],
        "transitions": len(transitions),
        "auto_on_time_2s": sum(0 <= d <= 2 for d in delays),
        "auto_late": sum(d > 2 for d in delays),
        "auto_missed": sum(x["delay_s"] is None for x in transitions),
        "auto_early": len(early),
        "auto_skipped_or_backwards": len(jumps),
        "median_delay_s": round(statistics.median([d for d in delays if d >= 0]), 2) if delays else None,
        "operator_corrections": operator,
        "highlight_coverage_pct": pct(aligned, lambda s: s["shown"] is not None),
        "highlight_median_abs_err": round(statistics.median(map(abs, errors)), 3) if errors else None,
        "highlight_within_0.10_pct": pct(errors, lambda e: abs(e) <= 0.10),
        "highlight_within_0.20_pct": pct(errors, lambda e: abs(e) <= 0.20),
        "highlight_max_ahead": round(max(errors), 3) if errors else None,
        "highlight_max_behind": round(-min(errors), 3) if errors else None,
        "highlight_during_dropped_median_err": round(statistics.median(dropped), 3) if dropped else None,
        "highlight_during_garbled_median_err": round(statistics.median(garbled), 3) if garbled else None,
        "highlight_longest_stuck_s": round(stuck, 1),
        "auto_moves_during_extra_lines": len(extra_moves),
        "transition_detail": transitions,
    }
    if args.out:
        args.out.write_text(json.dumps({**result, "moves": moves, "cues": cues, "samples": samples}, ensure_ascii=False, indent=1),
                            encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "transition_detail"}, ensure_ascii=False))
    for x in transitions:
        print(f"  → {x['to']:<24} {x['form']:<6} {'missed' if x['delay_s'] is None else str(x['delay_s']) + ' s'}")


if __name__ == "__main__":
    main()
