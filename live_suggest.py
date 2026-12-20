"""Windows input and advisory proposals for the loopback operator."""

import ctypes
import sys
import threading
import time
import uuid
from collections import deque
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
from datetime import datetime, timezone

from alignment import EVENT_MODES
from audio_input import AudioError, AudioWindow, QUIET_RMS, assess_window, is_quiet, new_stream, write_event
from audio_input import break_audio, carry_rhythm, continuing_voice, publication_wait
from audio_sync import HOP_SECONDS, MAX_RESULT_AGE, WINDOW_SECONDS, Match
from rehearsal_player import PracticeInput
from mic_bank import MicBank
from reply_cue import ReplyTracker
import os
from pathlib import Path

import numpy as np

from alignment import mono_samples
from reading_track import ReadingPace, line_ranges
from training_clips import Recorder, enabled as clips_enabled
from voice_turns import TurnCheck, VoiceTurns

# Pace fallback for Auto (see LiveSuggest.paced_end).
PACED_GRACE = 1.5      # seconds of singing after the paced highlight reached the end
MAX_PACED_MOVES = 2    # moves in a row on pace alone, before a recognised word is required


def sounddevice():
    try:
        import sounddevice as audio
        return audio
    except (ImportError, OSError) as error:
        raise AudioError("Windows audio input is unavailable. Install sounddevice with the Python used to run Paath.") from error


# Guards PortAudio's device list. Deliberately separate from the recital lock:
# Windows can take seconds to enumerate (or hang on a bad driver), and that must
# never block the arrow keys or the TV.
device_lock = threading.Lock()
open_streams = 0  # Microphones currently open; changed under device_lock.


def input_devices(refresh=False):
    audio = sounddevice()
    try:
        with device_lock, windows_audio_thread():
            # PortAudio caches its device list. Re-reading it means restarting
            # PortAudio, which is only safe with no stream open.
            if sys.platform == "win32":
                if refresh and audio._initialized and open_streams == 0:
                    audio._terminate()
                if not audio._initialized:
                    audio._initialize()
            hosts = audio.query_hostapis()
            return sorted(
                [{"id": i, "name": d["name"], "host": hosts[d["hostapi"]]["name"]}
                 for i, d in enumerate(audio.query_devices()) if d["max_input_channels"] > 0],
                key=lambda d: ("WASAPI" not in d["host"], d["name"], d["id"]),
            )
    except audio.PortAudioError as error:
        raise AudioError(f"Windows could not list microphones ({error}).") from error


@contextmanager
def windows_audio_thread():
    """Initialize COM on the worker that opens and closes the WASAPI stream."""
    if sys.platform != "win32":
        yield
        return
    ole = ctypes.WinDLL("ole32")
    ole.CoInitializeEx.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
    ole.CoInitializeEx.restype = ctypes.c_long
    result = ole.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    initialized_here = result in (0, 1)
    # RPC_E_CHANGED_MODE means this thread already has a COM apartment.
    if not initialized_here and result & 0xffffffff != 0x80010106:
        raise AudioError(f"Windows could not initialize the microphone thread (0x{result & 0xffffffff:08X}).")
    try:
        yield
    finally:
        if initialized_here:
            ole.CoUninitialize()


class Microphone:
    def __init__(self, device, canceled):
        self.audio = sounddevice()
        self.canceled = canceled
        self.lock = threading.Lock()
        self.chunks = deque(maxlen=round(WINDOW_SECONDS * 25) + 2)
        self.count = 0  # chunks received so far, for take_new()
        self.started = time.monotonic()
        self.last_dropout = 0
        self.stream = None
        with device_lock:
            self._open(device)

    def _open(self, device):
        global open_streams
        try:
            info = self.audio.query_devices(device, "input")
            self.rate = round(info["default_samplerate"])
            self.channels = 1
            try:
                self.audio.check_input_settings(device=device, channels=1, dtype="int16", samplerate=self.rate)
            except self.audio.PortAudioError:
                if info["max_input_channels"] < 2:
                    raise
                self.channels = 2
            self.stream = self.audio.RawInputStream(
                device=device, channels=self.channels, samplerate=self.rate, dtype="int16",
                blocksize=round(self.rate * 0.04), callback=self.callback,
            )
            self.stream.start()
            open_streams += 1
        except (ValueError, self.audio.PortAudioError) as error:
            if self.stream is not None:
                self.stream.close()
            raise AudioError(f"Could not open the selected microphone ({error}). Check Windows input settings.") from error

    def callback(self, data, frames, timing, status):
        if self.canceled.is_set():
            raise self.audio.CallbackStop
        now = time.monotonic()
        duration = frames / self.rate
        age = max(duration, timing.currentTime - timing.inputBufferAdcTime)
        start = now - age
        with self.lock:
            if status:
                self.chunks.clear()
                self.last_dropout = now
            self.chunks.append((start, start + duration, bytes(data)))
            self.count += 1

    def take_new(self, after):
        """Audio received since chunk number `after`: (window or None, new count)."""
        with self.lock:
            fresh = min(self.count - after, len(self.chunks))
            if fresh <= 0:
                return None, self.count
            chunks = list(self.chunks)[-fresh:]
            return AudioWindow(b"".join(c for _, _, c in chunks), self.rate, self.channels, chunks[-1][1]), self.count

    def interrupted(self, end):
        """Do not publish a result across an input overflow or device failure."""
        with self.lock:
            return self.last_dropout > end or not self.stream.active

    def window(self, since):
        with self.lock:
            latest = self.chunks[-1][1] if self.chunks else self.started
            chunks = [chunk for start, _, chunk in self.chunks if start >= since]
        if not self.stream.active or time.monotonic() - latest > 1.8:
            raise AudioError("The microphone stopped sending audio. Choose the input and restart Suggest.")
        return AudioWindow(b"".join(chunks), self.rate, self.channels, latest)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        global open_streams
        with device_lock:
            self.stream.close()
            open_streams -= 1


class LiveSuggest:
    def __init__(self, matcher, recognizer, lock, current_id, log_path, microphone=Microphone):
        self.matcher = matcher
        self.audio_ranges = matcher.ranges()
        self.recognizer = recognizer
        self.lock = lock
        self.log_path = log_path
        self.microphone = microphone
        self.instance = uuid.uuid4().hex
        self.active = False
        self.auto = False
        self.is_input_test = False
        self.advance = None
        self.practice = None
        self.is_practice = False
        self.practice_enabled = False
        self.worker = None
        self.cancel = None
        self.revision = 0
        self.setup = None
        self.profile = None
        self.timed_fallback = True
        self.models = []
        # Progress and pace through the current passage, for the TV highlight.
        self.reading = ReadingPace()
        self.paced_moves = 0    # Auto moves made on pace alone since words were last located
        self.on_change = None  # Recital wakes waiting TV pages through this.
        # Singer changes: the two singers alternate lines (see voice_turns.py).
        self.turns = VoiceTurns()
        self.turn_check = TurnCheck()
        self.turn_end = None    # (passage id, time) the second singer's line ended
        self.move_cause = None  # how the next move was made, set just before Auto moves
        self.starts_cache = {}
        self.stats = self.new_stats()
        root = Path(os.environ.get("PAATH_TRAINING_DIR") or Path(__file__).resolve().parent / "training-data")
        self.recorder = Recorder(root, matcher) if clips_enabled() else None
        self.passage_id = None
        self.reset(current_id)
        self.status = "manual"
        self.detail = ""

    def availability(self, passage_id):
        status = self.matcher.availability(passage_id)
        allowed = getattr(self.recognizer, "allowed", None)
        if self.active and status == "ready" and allowed is not None and passage_id not in allowed:
            return "recording_limit"
        return status

    # reset(), snapshot(), start() and stop() are called under the recital lock.
    def reset(self, passage_id):
        old = self.passage_id
        if old is not None and passage_id != old:
            cause = self.move_cause or self.manual_cause(old, passage_id)
            if self.active and not self.is_input_test and not self.is_practice:
                self.count_passage(old, cause)
                if self.recorder:
                    self.recorder.passage(passage_id, cause)
            self.turn_end = None
        self.move_cause = None
        self.doha_hold = None
        if passage_id != old:
            self.points, self.voice_heard, self.shown_since = [], False, time.monotonic()
        self.passage_id = passage_id
        self.reading.move_to(passage_id)
        self.revision += 1
        self.since = time.monotonic()
        self.proposal = None
        self.proposal_audio_end = 0
        self.level = 0
        self.latency_ms = None
        self.progress = None
        self.input_levels = {}
        self.selected_role = None
        self.turn_due = None
        self.deadline = self.last_heard = self.last_estimate = None
        self.proposal_estimated = False
        self.melody = False
        self.stage = self.period = self.recovery = None
        self.recent = ()
        if self.active:
            self.status = self.availability(passage_id)

    def tracking_light(self):
        """Only a fresh position match is green. Manual passages stay unmarked."""
        now = time.monotonic()
        if self.status=="unavailable":
            return "lost"
        if not self.active or self.is_input_test or self.availability(self.passage_id)!="ready":
            return None
        if self.status in ("interrupted","slow") or (self.recovery and now-self.recovery[1]<=3):
            return "lost"
        if self.status in ("refrain","opening"):
            return None
        if self.last_estimate is not None and now-self.last_estimate<5:
            return "estimated"
        if self.deadline is not None and -1.5<=self.deadline-now<=1.2:
            return "estimated"
        if self.last_heard is not None and now-self.last_heard<=4:
            return "confirmed"
        if self.deadline is not None and now<self.deadline:
            return "estimated"
        return "lost" if now-self.since>=4 else None

    def snapshot(self):
        proposal = (self.proposal if time.monotonic() - self.proposal_audio_end <= MAX_RESULT_AGE
                    else None)
        availability = self.availability(self.passage_id)
        closing = not self.active and self.worker is not None and self.worker.is_alive()
        return {
            "active": self.active, "auto": self.auto, "is_input_test": self.is_input_test,
            "ranges": self.audio_ranges,
            "status": self.status, "detail": self.detail,
            "level": self.level, "proposal": proposal, "revision": self.revision, "instance": self.instance,
            "can_start": availability == "ready" and not closing, "availability": availability, "closing": closing,
            "engine": self.recognizer.name, "latency_ms": self.latency_ms,
            "event_modes": True, "tracking_modes": list(EVENT_MODES), "models": self.models,
            "timed_fallback": self.timed_fallback,
            "progress": self.progress, "profile": self.profile, "setup": self.setup,
            "stage": self.stage, "period": self.period,
            "recovery": (self.matcher.steps[self.recovery[0]] if self.recovery
                         and time.monotonic()-self.recovery[1] <= 3 else None),
            "input_levels": self.input_levels, "selected_role": self.selected_role,
            "multi_input": True,
            "turn_remaining": (round(self.turn_due-time.monotonic(),1) if self.turn_due is not None else None),
            "estimate_in": (round(max(0,self.deadline-time.monotonic()),1) if self.deadline is not None else None),
            "proposal_estimated": bool(proposal and self.proposal_estimated),
            "melody": self.melody and self.last_estimate is not None and time.monotonic()-self.last_estimate<5,
            "tracking_light": self.tracking_light(),
            "practice_enabled": self.practice_enabled,
            "is_practice": self.is_practice,
            "practice_reader": self.practice.reader if self.practice else None,
            "practice_s": self.practice.position() if self.practice else None,
            "stats": self.stats_view(),
        }

    def start(self, device, revision, recognizer=None, practice=False, take=None, auto=False, test_input=False):
        if type(revision) is not int or revision != self.revision:
            raise ValueError("The current passage changed. Check it and start Suggest again.")
        if self.active:
            return
        if self.worker and self.worker.is_alive():
            raise ValueError("The previous microphone session is closing. Try again in a moment.")
        if not test_input and self.matcher.availability(self.passage_id) != "ready":
            raise ValueError("Select a चौपाई or दोहा followed by another चौपाई or दोहा with tracking text.")
        if practice and not self.practice_enabled:
            raise ValueError("Use Launch V3.cmd for practice with the recording.")
        devices = device.values() if isinstance(device,dict) else [device]
        if not practice and (not devices or any(type(d) is not int or d < 0 for d in devices)):
            raise ValueError("Choose a Windows microphone.")
        if recognizer is not None:
            self.recognizer = recognizer
        allowed = getattr(self.recognizer, "allowed", None)
        if not test_input and allowed is not None and self.passage_id not in allowed:
            raise ValueError("Select a passage from the first recording on pages 19–20 or choose Hindi audio alignment.")
        self.active = True
        self.auto = auto
        self.is_input_test = test_input
        self.is_practice = practice
        self.reset(self.passage_id)
        self.status = "opening"
        self.detail = ""
        canceled = self.cancel = threading.Event()
        task = self.run_input_test if test_input else self.run
        args = (device, canceled) if test_input else (device, canceled, self.passage_id if practice else None, take)
        self.worker = threading.Thread(target=task, args=args,
                                       daemon=True, name="paath-suggest")
        self.worker.start()

    def stop(self):
        if self.cancel:
            self.cancel.set()
        self.active = False
        self.auto = False
        self.is_input_test = False
        self.is_practice = False
        self.practice = None
        self.reset(self.passage_id)
        self.status = "manual"
        self.detail = ""

    def open_input(self, device, canceled):
        if isinstance(device,dict):
            return MicBank(device, canceled, self.microphone)
        return self.microphone(device, canceled)

    def run_input_test(self, device, canceled):
        """Report levels for 30 seconds without starting recognition or saving audio."""
        try:
            with windows_audio_thread(), self.open_input(device, canceled) as mic:
                end = time.monotonic() + 30
                while not canceled.is_set() and time.monotonic() < end:
                    level = mic.window(0).level()
                    with self.lock:
                        if canceled.is_set():
                            return
                        self.level = level
                        if isinstance(mic,MicBank):
                            self.input_levels, self.selected_role = mic.levels, mic.selected
                        self.status = "input_signal" if level >= QUIET_RMS else "input_quiet"
                    canceled.wait(0.15)
            with self.lock:
                if not canceled.is_set():
                    self.stop()
                    self.detail = "Input test finished."
        except (AudioError, OSError) as error:
            with self.lock:
                if not canceled.is_set():
                    self.stop()
                    self.status = "unavailable"
                    self.detail = str(error)

    def pending(self):
        with self.lock:
            return self.revision, self.passage_id, self.since

    def finish(self, canceled, revision, window, level, match, inference, log, session, origin, status,
               progress=None, turn_due=None, tracking=None):
        with self.lock:
            if canceled.is_set() or revision != self.revision:
                return
            now = time.monotonic()
            self.level = level
            self.latency_ms = round(inference * 1000) if inference else None
            self.progress = None
            self.turn_due = turn_due
            self.deadline = None
            self.stage = self.period = self.recovery = None
            if now - window.end > MAX_RESULT_AGE:
                self.turn_due = None
                self.status = "slow"
                self.proposal = None
                self.note_reading(None, None)
                return
            if status == "refrain" and self.status != status:
                write_event(log, event="refrain_hold", session=session, at_s=now - origin,
                            passage_id=self.passage_id, window_end_s=window.end - origin, revision=revision)
            if status == "interrupted" and self.status != status:
                write_event(log, event="input_gap", session=session, at_s=now - origin,
                            passage_id=self.passage_id, revision=revision)
            self.status = status
            if status == "listening":
                self.voice_heard = True
            self.note_reading(status, tracking)
            if status in ("interrupted","refrain"):
                self.last_heard = self.last_estimate = None
            if status in ("listening","quiet") and getattr(tracking,"model",None) is self.recognizer:
                if self.timed_fallback and getattr(self.recognizer,"timed_fallback",False):
                    self.deadline = tracking.deadline(self.matcher,self.passage_id,now)
                    if match is None:
                        match = tracking.estimate(self.matcher,self.passage_id,now)
                        if match:
                            self.deadline = None
                            write_event(log,event="estimated_return",session=session,revision=revision,
                                        at_s=now-origin,from_id=self.passage_id)
            if status == "listening":
                self.progress = progress
                if progress is not None:
                    self.last_heard = getattr(tracking,"progress_at",None) or now
                    self.last_estimate = None
                self.stage = getattr(tracking,"stage",None)
                self.recovery = getattr(tracking,"recovery",None)
                period = getattr(getattr(tracking,"timing",None),"period",None)
                if period and turn_due is not None:
                    self.period = round(period,1)
            if match is None and status == "listening":
                match = self.paced_end(now)
                if match:
                    write_event(log, event="paced_highlight_end", session=session, at_s=now - origin,
                                revision=revision, from_id=self.passage_id, moves=self.paced_moves)
            if match is None:
                # Give the operator the remainder of the existing two-second
                # validity window to tap a short-lived opening. Never re-arm Auto.
                if ((status != "listening" and not (status=="quiet" and self.proposal_estimated))
                        or self.auto or self.recovery or
                        self.profile not in EVENT_MODES or
                        now - self.proposal_audio_end > MAX_RESULT_AGE):
                    self.proposal = None
                return
            if match.cue == "reply_estimate" and self.auto:
                return
            if self.snapshot()["proposal"] is None:
                write_event(
                    log, event="proposal", session=session, at_utc=datetime.now(timezone.utc).isoformat(),
                    at_s=now - origin, window_start_s=window.start - origin, window_end_s=window.end - origin,
                    inference_ms=inference * 1000, revision=revision, **asdict(match),
                )
            melody = match.cue.startswith("tune_")
            estimated = melody or match.cue in ("estimated","reply_estimate","paced_end","timed_end","chaupai_end",
                                                "highlight_end")
            if self.auto and self.held_after_doha(match, now):
                return
            if self.auto and self.advance:
                paced = match.cue in ("highlight_end", "turn_end")
                overshoot = self.reading.finished_for(now) * self.reading.speed() if paced else 0
                self.move_cause = {"highlight_end": "auto_pace", "turn_end": "auto_singer"}.get(
                    match.cue, "auto_estimate" if estimated else "auto_words")
                moved = self.advance(match)
                self.move_cause = None
                if moved:
                    self.paced_moves = self.paced_moves + 1 if paced else 0
                    if paced:
                        # The singers began this चौपाई a moment ago: start the highlight there.
                        self.reading.fraction = min(0.3, overshoot)
                        self.reading.at = now
                    self.recent = carry_rhythm(tracking,self.matcher,match.from_id,match.passage_id)
                    # set_position has reset all evidence for the old passage.
                    if estimated:
                        self.last_estimate = now
                        self.melody = melody
                    else:
                        self.last_heard = now
                    write_event(log, event="auto_advance", session=session, at_s=now - origin,
                                revision=revision, **asdict(match))
                return
            self.proposal = self.matcher.steps[match.passage_id]
            self.proposal_audio_end = window.end
            self.proposal_estimated = estimated
            self.melody = melody
            self.last_estimate = now if estimated else None
            if not estimated:
                self.last_heard = now

    def paced_end(self, now):
        """Fallback when words go unrecognised: once the highlight, running at
        the singers' pace, has reached the end of a चौपाई and singing has gone
        on for PACED_GRACE seconds more, move to the next passage.

        Into a चौपाई or a दोहा, which follows its चौपाई directly. Never from
        a दोहा, छंद or any other passage: after those the singers add lines
        that are not in the book, for an unknown time, so only recognised
        words of the next line may move on. At most
        MAX_PACED_MOVES in a row without a recognised word, so a wrong pace
        can never run the TV far ahead. Caller holds the lock.
        """
        turn = self.turn_end is not None and self.turn_end[0] == self.passage_id
        paced = self.reading.pace is not None and self.reading.finished_for(now) >= PACED_GRACE
        if (not self.timed_fallback or self.recovery or not (turn or paced)
                or self.paced_moves >= MAX_PACED_MOVES or self.reading.passage_id != self.passage_id):
            return None
        index = self.matcher.indices.get(self.passage_id)
        if index is None or index + 1 >= len(self.matcher.ids):
            return None
        here, following = self.matcher.steps[self.passage_id], self.matcher.steps[self.matcher.ids[index + 1]]
        if (here["form"] != "चौपाई" or following["form"] not in ("चौपाई", "दोहा")
                or here.get("kand") != following.get("kand")
                or self.availability(self.passage_id) != "ready"):
            return None
        return Match(self.passage_id, self.matcher.ids[index + 1], 0, 0, None, "turn_end" if turn else "highlight_end")

    def held_after_doha(self, match, now):
        """After a दोहा the singers add lines that are not in the book, and one
        of them can sound like the next चौपाई. Move only when the next passage
        is heard a second time, 0.4–4 s after the first. Caller holds the lock."""
        if self.matcher.steps[self.passage_id]["form"] != "दोहा":
            return False
        held = self.doha_hold
        if held and held[0] == match.passage_id and 0.4 <= now - held[1] <= 4.0:
            return False
        if not held or held[0] != match.passage_id or now - held[1] > 4.0:
            self.doha_hold = (match.passage_id, now)
        return True

    @staticmethod
    def new_stats():
        return {"since": time.time(), "lines": 0, "lines_detected": 0, "words": 0, "words_detected": 0,
                "passages": 0, "moves": {}}

    def manual_cause(self, old, new):
        a, b = self.matcher.indices.get(old), self.matcher.indices.get(new)
        if a is not None and b is not None and b == a + 1:
            return "operator_next"
        if a is not None and b is not None and b == a - 1:
            return "operator_back"
        return "operator_jump"

    def count_passage(self, passage_id, cause):
        """Add the passage just left to the running detection figures. Caller holds the lock."""
        stats = self.stats
        stats["moves"][cause] = stats["moves"].get(cause, 0) + 1
        step = self.matcher.steps.get(passage_id)
        if (not step or not self.voice_heard or time.monotonic() - self.shown_since < 3
                or self.matcher.availability(passage_id) != "ready"):
            return
        spans, word_spans = line_ranges(step)
        found = [f for _, f in self.points]
        near = lambda a, b: any(a - 0.02 <= f <= b + 0.02 for f in found)
        stats["passages"] += 1
        stats["lines"] += len(spans)
        stats["lines_detected"] += sum(near(a, b) for a, b in spans)
        stats["words"] += len(word_spans)
        stats["words_detected"] += sum(near(a, b) for a, b in word_spans)

    def stats_view(self):
        stats = self.stats
        pct = lambda a, b: round(100 * a / b) if b else None
        return {**stats, "lines_pct": pct(stats["lines_detected"], stats["lines"]),
                "words_pct": pct(stats["words_detected"], stats["words"]),
                "singer_changes": self.turn_check.summary(),
                "training": self.recorder.summary() if self.recorder else None}

    def line_starts(self, index):
        if index not in self.starts_cache:
            ids = self.matcher.ids
            step = self.matcher.steps[ids[index]] if 0 <= index < len(ids) else {}
            self.starts_cache[index] = [a for a, _ in line_ranges(step)[0]]
        return self.starts_cache[index]

    def note_turns(self, turns, now):
        """Singer changes heard in the audio. Checked against located lines,
        and used only while reliable. Caller holds the lock."""
        self.turn_check.settle(now)
        before = self.reading.revision
        index = self.matcher.indices.get(self.passage_id)
        if index is None:
            return
        for t in turns:
            self.turn_check.reported(t, {index - 1: self.line_starts(index - 1), index: self.line_starts(index)})
            if not (self.turn_check.reliable() and self.active and self.timed_fallback
                    and self.reading.passage_id == self.passage_id):
                continue
            starts = self.line_starts(index)
            if len(starts) != 2:
                continue
            split, shown = starts[1], self.reading.projected(t)
            if split - 0.3 <= shown < split + 0.12:
                self.reading.jump(split, t)               # the second singer began line 2
            elif shown >= max(split + 0.25, 0.75):
                self.turn_end = (self.passage_id, t)      # line 2 is over: the first singer is back
        if self.reading.revision != before and self.on_change:
            self.on_change()

    def note_reading(self, status, tracking):
        """Pass located progress, or a pause, to the TV highlight. Caller holds the lock."""
        before = self.reading.revision
        fraction = located = None
        if tracking is not None:
            if getattr(tracking, "progress", None) is not None and tracking.progress_at is not None:
                fraction, located = tracking.progress / 100, tracking.progress_at   # चौपाई
            elif getattr(tracking, "reading_at", None) is not None:
                fraction, located = tracking.reading_progress, tracking.reading_at  # दोहा
        if status == "listening":
            if located is not None and (not self.points or located > self.points[-1][0]):
                self.points.append((located, fraction))
                index = self.matcher.indices.get(self.passage_id)
                if index is not None:
                    self.turn_check.located(located, index, fraction)
                if self.recorder:
                    self.recorder.located(located, fraction)
            if located is not None and self.reading.hear(fraction, located):
                self.paced_moves = 0  # words were found in this passage
            else:
                self.reading.resume()
        elif status in ("quiet", "refrain", "interrupted", "slow", None):
            self.reading.pause()
        if self.reading.revision != before and self.on_change:
            self.on_change()

    def listen_between_words(self, mic, taken, status, canceled, recording):
        """Feed the newest audio to the singer-change detector and the clip recorder."""
        if not hasattr(mic, "take_new"):
            return taken
        if taken is None and not isinstance(mic, MicBank):
            return getattr(mic, "count", 0)
        window, taken = mic.take_new(taken)
        if window is None or not window.pcm:
            return taken
        samples = mono_samples(np, window)
        turns = self.turns.feed(samples, window.end)
        if recording:
            self.recorder.feed(samples, window.end, status == "listening")
        with self.lock:
            if not canceled.is_set():
                self.note_turns(turns, time.monotonic())
        return taken

    def run(self, device, canceled, practice_start=None, take=None):
        origin = time.monotonic()
        session = uuid.uuid4().hex
        try:
            with self.log_path.open("a", encoding="utf-8") as log, ExitStack() as worker, ExitStack() as capture:
                if hasattr(self.recognizer,"listening"):
                    worker.enter_context(self.recognizer.listening(canceled))
                else:
                    self.recognizer.check()
                if canceled.is_set():
                    return
                mic = None
                replies = None
                stream_revision = None
                taken = None
                recording = False
                source = PracticeInput(self.recognizer, practice_start, take, self.matcher) if practice_start else None
                if source is None and self.microphone is Microphone:
                    worker.enter_context(windows_audio_thread())
                with self.lock:
                    if canceled.is_set():
                        return
                    self.practice = source
                write_event(log, event="session", session=session, device=device, recognizer=self.recognizer.name,
                            source="recording" if source else "microphone", mode="auto" if self.auto else "suggest",
                            at_utc=datetime.now(timezone.utc).isoformat())
                while not canceled.is_set():
                    if source and source.position() >= source.duration:
                        with self.lock:
                            if not canceled.is_set():
                                self.stop()
                                self.detail = "Practice complete. The TV stays on the current passage."
                        return
                    next_hop = time.monotonic() + getattr(self.recognizer, "hop_seconds", HOP_SECONDS)
                    with self.lock:
                        revision, passage_id, since = self.revision, self.passage_id, self.since
                        if revision != stream_revision:
                            stream = new_stream(self.recognizer,self.recent)
                            self.recent = ()
                            stream_revision = revision
                            write_event(log,event="tracking",session=session,at_s=time.monotonic()-origin,
                                        revision=revision,passage_id=passage_id,engine=self.recognizer.name,
                                        auto=self.auto,timed_fallback=getattr(self.recognizer,"timed_fallback",False))
                    status = self.availability(passage_id)
                    if status != "ready":
                        capture.close()
                        mic = None
                        replies = None
                        canceled.wait(HOP_SECONDS)
                        continue
                    width = getattr(self.recognizer, "window_seconds", WINDOW_SECONDS)
                    reply = None
                    if source:
                        window = source.window(since, width)
                    else:
                        if mic is None:
                            mic = capture.enter_context(self.open_input(device, canceled))
                            taken = None
                            if self.recorder and not recording and not self.is_input_test:
                                with self.lock:
                                    if not canceled.is_set():
                                        self.recorder.start(self.passage_id, getattr(mic, "selected", None))
                                        recording = True
                        window = mic.window(since).trailing(width)
                        if isinstance(mic,MicBank):
                            if (not self.auto and self.profile == "very_aggressive" and self.timed_fallback
                                    and not mic.lost_source and mic.levels.get("primary") is not None):
                                replies = replies or ReplyTracker()
                                try:
                                    reply = replies.observe(mic.mics["primary"].window(0),since,passage_id,self.matcher)
                                except AudioError:
                                    replies = None
                            else:
                                replies = None
                            if mic.lost_source:
                                stream = new_stream(self.recognizer)
                            elif mic.switched:
                                if hasattr(stream, "change_input"):
                                    stream.change_input()
                                elif not break_audio(stream):
                                    stream = new_stream(self.recognizer)
                            if hasattr(stream,"input_quality"):
                                stream.input_quality = mic.quality
                            with self.lock:
                                if not canceled.is_set() and revision == self.revision:
                                    if mic.selected != self.selected_role:
                                        write_event(log,event="input_selected",session=session,
                                                    at_s=time.monotonic()-origin,role=mic.selected)
                                    self.input_levels, self.selected_role = mic.levels, mic.selected
                    level = window.level()
                    match, elapsed = None, 0
                    if window.duration >= 0.25:
                        status = "quiet" if is_quiet(self.recognizer, window, level) else "listening"
                        delay = (self.recognizer.onset_delay(window) if status == "listening" and
                                 hasattr(self.recognizer, "onset_delay") else 0)
                        if delay:
                            next_hop = min(next_hop, time.monotonic() + delay)
                            if not break_audio(stream):
                                stream_revision = None
                        elif status == "listening":
                            started = time.monotonic()
                            match, refrain, _ = assess_window(stream, self.matcher, passage_id, window)
                            elapsed = time.monotonic() - started
                            # Wait outside the recital lock. finish() checks the
                            # revision again after a phone or laptop correction.
                            wait = publication_wait(match, time.monotonic() - window.end)
                            if wait and canceled.wait(wait):
                                return
                            if match and match.cue in ("paced_end","timed_end"):
                                fresh = (source.window(window.end, .32) if source
                                         else (mic.fresh(window.end) if isinstance(mic,MicBank)
                                               else mic.window(window.end)).trailing(.32))
                                if not continuing_voice(window, fresh):
                                    match = None
                                    stream_revision = None
                            if refrain:
                                status = "refrain"
                        elif not break_audio(stream,window.end):
                            stream_revision = None
                    elif not getattr(getattr(stream,"timing",None),"recent",()) or window.start > since + .25:
                        stream_revision = None
                    if mic is not None and not source:
                        taken = self.listen_between_words(mic, taken, status, canceled, recording)
                    if time.monotonic() - window.end > MAX_RESULT_AGE:
                        stream_revision = None
                    if mic is not None and hasattr(mic, "interrupted") and mic.interrupted(window.end):
                        match, status, level = None, "interrupted", 0
                        stream_revision = None
                    valid = stream_revision == revision
                    if (reply and valid and match is None and status in ("quiet","listening")
                            and not getattr(stream,"recovery",None) and not stream.timing.repeated
                            and not stream.timing.paused):
                        match = reply
                    self.finish(canceled, revision, window, level, match, elapsed, log, session, origin, status,
                                getattr(stream, "progress", None) if valid else None,
                                getattr(getattr(stream,"timing",None),"due",None) if valid else None,
                                stream if valid else None)
                    canceled.wait(max(0, next_hop - time.monotonic()))
        except Exception as error:
            with self.lock:
                if not canceled.is_set():
                    self.stop()
                    self.status = "unavailable"
                    self.detail = (str(error) if isinstance(error, (AudioError, OSError, RuntimeError)) else
                                   f"Audio stopped ({type(error).__name__}). Check the input and restart Suggest.")
        finally:
            if self.recorder:
                self.recorder.stop()
