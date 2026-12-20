"""Read-only score and an optional acoustic reference for matching known playback."""

import json
import re
import time
import wave
from pathlib import Path

from alignment import RATE, mono_samples
from audio_input import AudioError, AudioWindow
from audio_sync import PRINTED_PREFIX, Match
from recording_marks import checked_time, load_marks


RECORDING = Path(__file__).resolve().parent / "rehearsal" / "reader-a" / "first-doha.wav"


def score_for_player(matcher, recording=RECORDING):
    try:
        with wave.open(str(recording), "rb") as audio:
            duration = audio.getnframes() / audio.getframerate()
    except (wave.Error, EOFError) as error:
        raise ValueError("Invalid WAV.") from error
    reader, marks, intervals = load_marks(recording.with_suffix(".marks.json"), recording, duration, matcher)
    tail = next((item for item in intervals if item["kind"] == "refrain"), None)
    if not tail or not marks[-1]["at_s"] < tail["start_s"] < tail["mangal_s"] < tail["end_s"]:
        raise ValueError("Missing closing cues.")
    blocks = []
    stop = tail["start_s"]
    for mark in reversed(marks):
        step = matcher.steps[mark["passage_id"]]
        phrases = [part for line in step["lines"] for part in (
            re.split(r"(?<=।)\s+", line) if step["form"] == "चौपाई" else [PRINTED_PREFIX.sub("", line)]
        )]
        times = mark["phrases_s"]
        if (len(phrases) != len(times) or times[0] != mark["at_s"] or
                any(checked_time(t, duration) >= u for t, u in zip(times, times[1:] + [stop]))):
            raise ValueError("Incorrect phrase cues.")
        blocks.append({**mark, "phrases": phrases, "form": step["form"],
                       "page": step["printed_pages"][0], "number": step.get("verse_number")})
        stop = mark["at_s"]
    return {"reader": reader, "duration": duration, "blocks": blocks[::-1], "tail": tail}


class RecordingMatch:
    """Find a short sound pattern anywhere in the supplied take, independent of the input clock."""

    name = "First doha recording match"
    window_seconds = 1.4
    hop = 320
    frame = 640

    def __init__(self, matcher):
        self.matcher = matcher
        self.reference = None
        self.allowed = set(matcher.ids[matcher.indices["baal-chaupai-p019-01"]:matcher.indices["baal-doha-01"] + 1])

    def check(self):
        if self.reference is not None:
            return
        try:
            import numpy as np
            self.np = np
            score = score_for_player(self.matcher)
            self.blocks = score["blocks"]
            self.tail = score["tail"]["start_s"]
            with wave.open(str(RECORDING), "rb") as wav:
                audio = AudioWindow(wav.readframes(wav.getnframes()), wav.getframerate(),
                                    wav.getnchannels(), score["duration"])
            self.reference = self.features(mono_samples(np, audio))
        except (ImportError, OSError, ValueError, TypeError, KeyError, IndexError, wave.Error) as error:
            raise AudioError("Recording match requires NumPy and the original first-doha WAV and marks.") from error

    def features(self, pcm):
        # Spectral shape and changes over time. Each frame ignores overall loudness.
        np = self.np
        frames = np.lib.stride_tricks.sliding_window_view(pcm, self.frame)[::self.hop]
        power = abs(np.fft.rfft(frames * np.hanning(self.frame))) ** 2
        edges = np.round(np.geomspace(4, 220, 25)).astype(int)
        bands = np.log(1e-8 + np.add.reduceat(power[:, :edges[-1]], edges[:-1], axis=1))
        bands -= bands.mean(axis=1, keepdims=True)
        return bands.astype("float32")

    def locate(self, samples):
        np = self.np
        query = self.features(samples)
        query -= query.mean(axis=0)
        size = len(query)
        # Compare against all offsets, including the chant and unrelated passages.
        # Subtract each offset's mean spectrum to reduce fixed room coloration.
        ref = self.reference
        windows = np.lib.stride_tricks.sliding_window_view(ref, size, axis=0)
        dot = np.einsum("ijk,kj->i", windows, query)
        means = windows.mean(axis=2)
        norm2 = np.einsum("ijk,ijk->i", windows, windows) - size * (means ** 2).sum(axis=1)
        scores = dot / np.sqrt(np.maximum(1e-6, norm2 * (query ** 2).sum()))
        best = int(scores.argmax())
        end = ((best + size - 1) * self.hop + self.frame) / RATE
        rival = scores[abs(np.arange(len(scores)) - best) > 12].max()
        return end, float(scores[best]), float(rival)

    def assess(self, matcher, passage_id, window):
        if passage_id not in self.allowed or matcher.availability(passage_id) != "ready" or window.duration < 1.0:
            return None, False, ""
        end, score, rival = self.locate(mono_samples(self.np, window.trailing(self.window_seconds)))
        if score < 0.68 or score - rival < 0.15:
            return None, False, ""
        block = next((b for b in reversed(self.blocks) if b["at_s"] <= end), None)
        if end >= self.tail:
            return None, True, ""
        if not block or end - block["at_s"] < 0.55:
            return None, False, ""
        following = matcher.ids[matcher.indices[passage_id] + 1]
        if following != block["passage_id"]:
            return None, False, ""
        return Match(passage_id, following, round(score, 3), round(rival, 3), None), False, ""


class PracticeInput:
    """Play a local take in real time and expose only audio that has already elapsed."""

    def __init__(self, engine, passage_id, take=None, matcher=None):
        try:
            if take:
                path, marks_file = take
                if json.loads(marks_file.read_text(encoding="utf-8")).get("split") == "evaluation":
                    raise AudioError("This clip is reserved for independent evaluation.")
            else:
                path = RECORDING
            with wave.open(str(path), "rb") as wav:
                if (wav.getsampwidth(), wav.getnchannels(), wav.getframerate()) != (2, 1, RATE):
                    raise AudioError("Import a mono 16 kHz PCM WAV for practice.")
                self.duration = wav.getnframes() / RATE
                if take:
                    self.reader, blocks, _ = load_marks(marks_file, path, self.duration, matcher)
                else:
                    self.reader, blocks = "First doha", engine.blocks
                block = next((b for b in blocks if b["passage_id"] == passage_id), None)
                if not block:
                    raise AudioError("Select a passage marked in this recording, then restart practice.")
                self.offset = max(0, block["at_s"] - 1.5) if block == blocks[0] else block["at_s"]
                self.pcm = wav.readframes(wav.getnframes())
        except (OSError, wave.Error, EOFError, KeyError, ValueError, TypeError) as error:
            raise AudioError("Check the local recording and matching passage marks.") from error
        self.origin = time.monotonic() - self.offset

    def position(self):
        return time.monotonic() - self.origin

    def window(self, since, width):
        last = min(len(self.pcm) // 2, int(self.position() * RATE))
        first = max(0, int((since - self.origin) * RATE) + 1,
                    round(self.offset * RATE), last - round(width * RATE))
        return AudioWindow(self.pcm[first * 2:last * 2], RATE, 1, self.origin + last / RATE)
