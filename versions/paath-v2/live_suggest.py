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

from audio_input import AudioError, AudioWindow, QUIET_RMS, assess_window, new_stream, write_event
from audio_sync import HOP_SECONDS, MAX_RESULT_AGE, WINDOW_SECONDS
from rehearsal_player import PracticeInput


def sounddevice():
    try:
        import sounddevice as audio
        return audio
    except (ImportError, OSError) as error:
        raise AudioError("Windows audio input is unavailable. Install sounddevice with the Python used to run Paath.") from error


def input_devices(refresh=False):
    audio = sounddevice()
    try:
        with windows_audio_thread():
            # PortAudio caches its device list. The caller allows a refresh
            # only after the old capture thread has completely stopped.
            if sys.platform == "win32":
                if refresh and audio._initialized:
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
        self.chunks = deque(maxlen=round(WINDOW_SECONDS * 10))
        self.started = time.monotonic()
        self.last_dropout = 0
        self.stream = None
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
                blocksize=round(self.rate * 0.1), callback=self.callback,
            )
            self.stream.start()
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
        self.stream.close()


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
        self.passage_id = passage_id
        self.revision += 1
        self.since = time.monotonic()
        self.proposal = None
        self.proposal_audio_end = 0
        self.level = 0
        self.latency_ms = None
        if self.active:
            self.status = self.availability(passage_id)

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
            "practice_enabled": self.practice_enabled,
            "is_practice": self.is_practice,
            "practice_reader": self.practice.reader if self.practice else None,
            "practice_s": self.practice.position() if self.practice else None,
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
            raise ValueError("Use Launch V2.cmd for practice with the recording.")
        if not practice and (type(device) is not int or device < 0):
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

    def run_input_test(self, device, canceled):
        """Report levels for 30 seconds without starting recognition or saving audio."""
        try:
            with windows_audio_thread(), self.microphone(device, canceled) as mic:
                end = time.monotonic() + 30
                while not canceled.is_set() and time.monotonic() < end:
                    level = mic.window(0).level()
                    with self.lock:
                        if canceled.is_set():
                            return
                        self.level = level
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

    def finish(self, canceled, revision, window, level, match, inference, log, session, origin, status):
        with self.lock:
            if canceled.is_set() or revision != self.revision:
                return
            now = time.monotonic()
            self.level = level
            self.latency_ms = round(inference * 1000) if inference else None
            if now - window.end > MAX_RESULT_AGE:
                self.status = "slow"
                self.proposal = None
                return
            if status == "refrain" and self.status != status:
                write_event(log, event="refrain_hold", session=session, at_s=now - origin,
                            passage_id=self.passage_id, window_end_s=window.end - origin, revision=revision)
            if status == "interrupted" and self.status != status:
                write_event(log, event="input_gap", session=session, at_s=now - origin,
                            passage_id=self.passage_id, revision=revision)
            self.status = status
            if match is None:
                self.proposal = None
                return
            if self.snapshot()["proposal"] is None:
                write_event(
                    log, event="proposal", session=session, at_utc=datetime.now(timezone.utc).isoformat(),
                    at_s=now - origin, window_start_s=window.start - origin, window_end_s=window.end - origin,
                    inference_ms=inference * 1000, revision=revision, **asdict(match),
                )
            if self.auto and self.advance:
                if self.advance(match):
                    write_event(log, event="auto_advance", session=session, at_s=now - origin,
                                revision=revision, **asdict(match))
                return
            self.proposal = self.matcher.steps[match.passage_id]
            self.proposal_audio_end = window.end

    def run(self, device, canceled, practice_start=None, take=None):
        origin = time.monotonic()
        session = uuid.uuid4().hex
        try:
            self.recognizer.check()
            if canceled.is_set():
                return
            with self.log_path.open("a", encoding="utf-8") as log, ExitStack() as worker, ExitStack() as capture:
                mic = None
                stream_revision = None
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
                    next_hop = time.monotonic() + HOP_SECONDS
                    revision, passage_id, since = self.pending()
                    if revision != stream_revision:
                        stream = new_stream(self.recognizer)
                        stream_revision = revision
                    status = self.availability(passage_id)
                    if status != "ready":
                        capture.close()
                        mic = None
                        canceled.wait(HOP_SECONDS)
                        continue
                    width = getattr(self.recognizer, "window_seconds", WINDOW_SECONDS)
                    if source:
                        window = source.window(since, width)
                    else:
                        if mic is None:
                            mic = capture.enter_context(self.microphone(device, canceled))
                        window = mic.window(since).trailing(width)
                    level = window.level()
                    match, elapsed = None, 0
                    if window.duration >= 0.25:
                        status = "quiet" if level < QUIET_RMS else "listening"
                        delay = (self.recognizer.onset_delay(window) if status == "listening" and
                                 hasattr(self.recognizer, "onset_delay") else 0)
                        if delay:
                            next_hop = min(next_hop, time.monotonic() + delay)
                            stream_revision = None
                        elif status == "listening":
                            started = time.monotonic()
                            match, refrain, _ = assess_window(stream, self.matcher, passage_id, window)
                            elapsed = time.monotonic() - started
                            # Wait outside the recital lock. finish() checks the
                            # revision again after a phone or laptop correction.
                            if match and match.delay and canceled.wait(match.delay):
                                return
                            if refrain:
                                status = "refrain"
                        else:
                            stream_revision = None
                    else:
                        stream_revision = None
                    if time.monotonic() - window.end > MAX_RESULT_AGE:
                        stream_revision = None
                    if mic is not None and hasattr(mic, "interrupted") and mic.interrupted(window.end):
                        match, status, level = None, "interrupted", 0
                        stream_revision = None
                    self.finish(canceled, revision, window, level, match, elapsed, log, session, origin, status)
                    canceled.wait(max(0, next_hop - time.monotonic()))
        except Exception as error:
            with self.lock:
                if not canceled.is_set():
                    self.stop()
                    self.status = "unavailable"
                    self.detail = (str(error) if isinstance(error, (AudioError, OSError, RuntimeError)) else
                                   f"Audio stopped ({type(error).__name__}). Check the input and restart Suggest.")
