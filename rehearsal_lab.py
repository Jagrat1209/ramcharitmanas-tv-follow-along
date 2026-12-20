"""Laptop-only local library, private cue revisions and cancellable rehearsal jobs."""

import hashlib
import io
import json
import math
import re
import statistics
import threading
import uuid
import wave
from datetime import datetime, timezone
from pathlib import Path

from contextlib import nullcontext
from audio_input import AudioError, LocalWhisper
from alignment import EVENT_MODES, HindiAlignment, RATE
from draft_cues import draft_cues
from recording_marks import INTERVAL_TYPES, level_pattern, same_pattern, sha256, validate_marks
from rehearsal_player import RECORDING
from replay import rehearsal_benchmark, replay


MAX_CLIP = 64 * 1024 * 1024
KEY = re.compile(r"[0-9a-f]{64}")
EDITION = re.compile(r"[0-9a-f]{32}")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_new(path, data):
    # Publish complete documents only. Every save creates a separate revision.
    pending = path.with_name(uuid.uuid4().hex + ".part")
    try:
        with pending.open("x", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False, indent=2, allow_nan=False)
            out.write("\n")
        pending.rename(path)
    finally:
        pending.unlink(missing_ok=True)


def describe_wav(source):
    try:
        with wave.open(source, "rb") as wav:
            if (wav.getnchannels(), wav.getframerate(), wav.getsampwidth()) != (1, RATE, 2):
                raise ValueError("Use a 16 kHz mono PCM WAV or import the original in the browser.")
            frames = wav.getnframes()
            if frames < RATE or frames * 2 > MAX_CLIP:
                raise ValueError("Choose a recording between one second and 34 minutes.")
            pcm = wav.readframes(frames)
            if len(pcm) != frames * 2:
                raise ValueError("The recording ends before its WAV header says it should.")
            return frames / RATE, hashlib.sha256(pcm).hexdigest()
    except (wave.Error, EOFError) as error:
        raise ValueError("The audio is not a complete PCM WAV.") from error


class Stopped(Exception):
    pass


def totals(rows):
    """Count the individual transitions once. Never average per-clip percentages."""
    runs = [row for row in rows if row.get("report")]
    if not runs:
        return None
    fields = ("transitions", "within_2s", "late", "never_proposed_in_transition",
              "false_advances", "distant_advances")
    metrics = {k: sum(row["report"][k] for row in runs) for k in fields}
    for group in ("false_during", "marked_intervals"):
        metrics[group] = {k: sum(row["report"][group][k] for row in runs) for k in INTERVAL_TYPES}
    n = metrics["transitions"]
    delays = sorted(delay for row in runs for delay in row.get("delays", []))
    metrics.update(
        scored_takes=len(runs),
        within_2s_percent=round(100 * metrics["within_2s"] / n, 2) if n else None,
        delay_s_median=round(statistics.median(delays), 3) if delays else None,
        delay_s_p95=round(delays[math.ceil(0.95 * len(delays)) - 1], 3) if delays else None,
    )
    return metrics


class Rehearsals:
    def __init__(self, root, matcher, version):
        self.root = Path(root)
        self.matcher = matcher
        self.version = version
        self.lock = threading.RLock()
        self.worker = None
        self.cancel = threading.Event()
        self.job = {"status": "idle"}

    def audio_path(self, key):
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise ValueError("Select a saved recording.")
        return self.root / key / "audio.wav"

    def add(self, payload):
        if len(payload) > MAX_CLIP:
            raise ValueError("Choose a shorter recording.")
        duration, _ = describe_wav(io.BytesIO(payload))
        key = hashlib.sha256(payload).hexdigest()
        audio = self.audio_path(key)
        with self.lock:
            audio.parent.mkdir(parents=True, exist_ok=True)
            if not audio.exists():
                pending = audio.with_name(uuid.uuid4().hex + ".part")
                try:
                    with pending.open("xb") as out:
                        out.write(payload)
                    pending.rename(audio)
                finally:
                    pending.unlink(missing_ok=True)
            elif sha256(audio) != key:
                raise ValueError("The saved WAV has changed. Check the rehearsal folder.")
        return {"key": key, "duration": duration}

    def revision(self, key, revision):
        if not isinstance(revision, str) or not EDITION.fullmatch(revision):
            raise ValueError("Select a saved set of marks.")
        return self.audio_path(key).with_name(revision + ".marks.json")

    def save(self, command):
        key = command.get("key")
        audio = self.audio_path(key)
        if not audio.is_file() or sha256(audio) != key:
            raise ValueError("Import the original audio before saving these marks.")
        duration, fingerprint = describe_wav(str(audio))
        data = command.get("data")
        reader, marks, intervals = validate_marks(data, key, duration, self.matcher)
        split = data.get("split")
        if split not in ("tuning", "evaluation"):
            raise ValueError("Choose tuning or independent evaluation.")
        assisted = any(p.get("source") == "draft" for p in marks)
        if split == "evaluation":
            if assisted or data.get("confirmed") is not True:
                raise ValueError("Evaluation requires independently tapped and reviewed passage starts.")
            if RECORDING.exists() and (fingerprint == describe_wav(str(RECORDING))[1] or
                                       same_pattern(level_pattern(audio), level_pattern(RECORDING))):
                raise ValueError("The first recording was used for tuning. Keep it in the tuning set.")
        revision = uuid.uuid4().hex
        record = {"schema": 1, "reader": reader, "audio_sha256": key, "duration_s": duration,
                  "split": split, "marks": marks, "intervals": intervals,
                  "created": now(), "source": "draft" if assisted else "manual",
                  "confirmed": data.get("confirmed") is True}
        with self.lock:
            role = self.root / (fingerprint + ".split.json")
            if role.exists() and read_json(role)["split"] != split:
                raise ValueError("This audio already belongs to a different set. Keep tuning and evaluation separate.")
            if not role.exists():
                # Keep re-encodes together and avoid double counting multiple versions.
                nearby = {item["key"]: item for item in self.library()
                          if abs(item["duration_s"] - duration) < 1}
                group = fingerprint
                if nearby:
                    pattern = level_pattern(audio)
                    for other_key, prior in nearby.items():
                        other = self.audio_path(other_key)
                        if other.exists() and same_pattern(pattern, level_pattern(other)):
                            if prior["split"] != split:
                                raise ValueError("This sounds like a take saved in the other set. Keep both copies together.")
                            group = prior["group"]
                            break
                write_new(role, {"split": split, "group": group})
            record["group"] = read_json(role).get("group", fingerprint)
            write_new(self.revision(key, revision), record)
        return {"key": key, "revision": revision}

    def library(self):
        takes = []
        for path in self.root.glob("*/*.marks.json"):
            key, revision = path.parent.name, path.name.split(".")[0]
            if not KEY.fullmatch(key) or not EDITION.fullmatch(revision):
                continue
            try:
                data = read_json(path)
                takes.append({"key": key, "revision": revision, "reader": data["reader"],
                              "group": data.get("group", key),
                              "split": data["split"], "duration_s": data["duration_s"],
                              "count": len(data["marks"]), "created": data["created"],
                              "start": data["marks"][0]["passage_id"], "updated": path.stat().st_mtime_ns})
            except (ValueError, KeyError, IndexError, OSError, TypeError):
                continue
        return sorted(takes, key=lambda t: t["updated"], reverse=True)

    def comparison(self):
        rows, seen = [], set()
        eligible = {step for step in self.matcher.ids if self.matcher.availability(step) == "ready"}
        for take in self.library():
            if take["group"] in seen:
                continue
            seen.add(take["group"])
            row = {name: take[name] for name in ("key", "reader", "split", "revision", "created")}
            path = self.revision(take["key"], take["revision"])
            for filename in sorted(path.parent.glob(take["revision"] + "-*.report.json"),
                                   key=lambda p: p.stat().st_mtime_ns, reverse=True):
                data = read_json(filename)
                if data["version"] == self.version:
                    measured = [m["passage_id"] for m in read_json(path)["marks"][:-1]
                                if m["passage_id"] in eligible]
                    row.update(report=data["report"], finished=data["finished"],
                               measured=measured,
                               delays=[p["delay_s"] for p in data["proposals"] if p.get("correct")])
                    break
            rows.append(row)
        by_label = {row["reader"].strip().casefold() for row in rows if row["split"] == "tuning"}
        overlap = {row["reader"] for row in rows if row["split"] == "evaluation"
                   and row["reader"].strip().casefold() in by_label}
        groups = {}
        for split in ("tuning", "evaluation"):
            subset = [row for row in rows if row["split"] == split]
            metrics = groups[split] = totals(subset)
            if metrics is None:
                continue
            measured = {s for row in subset for s in row.get("measured", ())}
            metrics.update(covered_pairs=len(measured), eligible_pairs=len(eligible),
                           pending_takes=len(subset) - metrics["scored_takes"])
            if split == "evaluation":
                decision = rehearsal_benchmark(metrics["transitions"], metrics["within_2s"],
                                               metrics["false_advances"], metrics["marked_intervals"])
                if decision == "go" and (overlap or metrics["pending_takes"]):
                    decision = "incomplete: check the reader split and untested takes"
                metrics["benchmark"] = decision
        return {"version": self.version, "rows": rows, "groups": groups, "shared_readers": sorted(overlap)}

    def details(self, key, revision):
        filename = self.revision(key, revision)
        data = read_json(filename)
        reports = [read_json(p) for p in filename.parent.glob(revision + "-*.report.json")]
        return {"data": data, "reports": sorted(reports, key=lambda r: r["finished"], reverse=True)}

    def begin(self, command):
        key = command.get("key")
        revision = command.get("revision")
        action = command.get("action")
        marks_path = self.revision(key, revision)
        if action not in ("draft", "score"):
            raise ValueError("Choose a draft or a timed replay.")
        prediction = command.get("prediction","guarded")
        if prediction not in ("guarded","alternating","sensitive",*EVENT_MODES,
                              "whisper-base","whisper-small"):
            raise ValueError("Choose a listed Hindi recognizer.")
        fallback = command.get("timed_fallback",False)
        if type(fallback) is not bool or (fallback and prediction not in EVENT_MODES):
            raise ValueError("Timed fallback needs Safe, Balanced, Aggressive or Very Aggressive.")
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise ValueError("Wait for the current rehearsal to finish or cancel it.")
            data = read_json(marks_path)
            if action == "draft" and (data["split"] != "tuning" or len(data["marks"]) != 1):
                raise ValueError("Start with one manually tapped passage in a tuning recording.")
            job = {"id": uuid.uuid4().hex, "action": action, "key": key, "revision": revision,
                   "status": "running", "fraction": 0.0, "prediction": prediction, "timed_fallback":fallback}
            self.job = job
            self.cancel = threading.Event()
            self.worker = threading.Thread(target=self.run, args=(job, data), daemon=True, name="paath-rehearsal")
            self.worker.start()
            return dict(job)

    def status(self):
        with self.lock:
            return dict(self.job)

    def stop(self, job_id):
        with self.lock:
            if self.job.get("id") == job_id and self.job["status"] == "running":
                self.cancel.set()
                self.job["status"] = "stopping"
            return dict(self.job)

    def progress(self, fraction):
        if self.cancel.is_set():
            raise Stopped()
        with self.lock:
            self.job["fraction"] = round(fraction, 4)

    def run(self, job, data):
        audio = self.audio_path(job["key"])
        marks_file = self.revision(job["key"], job["revision"])
        stem = job["revision"] + "-" + job["id"]
        try:
            self.progress(0)
            if sha256(audio) != job["key"]:
                raise ValueError("Saved audio changed. Import it again before continuing.")
            if job["action"] == "draft":
                first = data["marks"][0]
                cues = draft_cues(audio, self.matcher, first["passage_id"], first["at_s"], self.progress)
                result = {"marks": cues}
            else:
                log = audio.with_name(stem + ".jsonl")
                version = self.version + (f" {job['prediction']} trial" if job["prediction"]!="guarded" else "")
                if job["prediction"] == "balanced":
                    version = self.version + " balanced with chant checks"
                if job["prediction"] in EVENT_MODES:
                    version += " · timed fallback " + ("on" if job["timed_fallback"] else "off")
                if job["prediction"].startswith("whisper-"):
                    engine = LocalWhisper(job["prediction"].split("-")[1])
                    # Slow inferences still count as stale in replay. Collect
                    # their latency instead of aborting the whole benchmark.
                    engine.request_timeout = 15
                    session = engine.listening(self.cancel)
                else:
                    engine = HindiAlignment(prediction=job["prediction"],timed_fallback=job["timed_fallback"])
                    session = nullcontext()
                with session:
                    self.progress(0)
                    report = replay(audio, marks_file, log, self.matcher, engine, data["split"],
                                    model=version + " " + engine.name, progress=self.progress)
                proposals = []
                with log.open(encoding="utf-8") as events:
                    for line in events:
                        event = json.loads(line)
                        if event["event"] == "proposal":
                            proposals.append(event)
                result = {"report": report, "proposals": proposals, "version": version,
                          "finished": now(), "split": data["split"], "log": log.name}
            with self.lock:
                self.progress(1)
                if job["action"] == "score":
                    write_new(audio.with_name(stem + ".report.json"), result)
                job.update(status="finished", result=result)
        except Stopped:
            with self.lock:
                job.update(status="cancelled")
        except (AudioError, TypeError, ValueError, KeyError, OSError, wave.Error, EOFError) as error:
            with self.lock:
                job.update(status="failed", error=str(error))
        finally:
            with self.lock:
                if job["status"] in ("running", "stopping"):
                    job.update(status="failed", error="This rehearsal could not be processed. Check the console.")
