"""Validate WAV identity, passage sequence and time intervals for playback and scoring."""

import hashlib
import json
import math
import wave
from array import array


INTERVAL_TYPES = ("pause", "repeat", "handover", "refrain")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as recording:
        for chunk in iter(lambda: recording.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def level_pattern(path):
    """Short-time energy for duplicate checks across WAV headers and encodings."""
    pattern = array("f")
    with wave.open(str(path), "rb") as source:
        if source.getsampwidth() != 2:
            return pattern
        count = max(1, round(source.getframerate() / 20))
        channels = source.getnchannels()
        while True:
            chunk = source.readframes(count)
            if len(chunk) != count * channels * 2:
                break
            # Subsample the PCM for a quick, channel-independent envelope.
            samples = array("h", chunk)[::channels * 4]
            pattern.append(math.log1p(sum(x * x for x in samples) / len(samples)))
    return pattern


def same_pattern(left, right):
    """Catch a second decode or a gain change of the same take. Not speaker ID."""
    length = min(len(left), len(right))
    if length < 80 or abs(len(left) - len(right)) > 20:
        return False
    for lag in (0, -1, 1, -2, 2, -3, 3):
        lo = max(0, lag)
        hi = max(0, -lag)
        n = length - abs(lag)
        one = left[lo:lo+n]
        two = right[hi:hi+n]
        m1, m2 = sum(one) / n, sum(two) / n
        xx = sum((v - m1)**2 for v in one)
        yy = sum((v - m2)**2 for v in two)
        if min(xx, yy) < 0.05 * n:
            continue
        xy = sum((x - m1) * (y - m2) for x, y in zip(one, two))
        if xy > 0.95 * math.sqrt(xx * yy):
            return True
    return False


def checked_time(value, duration):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= duration:
        raise ValueError(f"Invalid recording timestamp {value!r}.")
    return value


def load_marks(path, recording, duration, matcher):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return validate_marks(data, sha256(recording), duration, matcher)


def validate_marks(data, digest, duration, matcher):
    if not isinstance(data, dict) or data.get("schema") != 1 or data.get("audio_sha256") != digest:
        raise ValueError("The marks belong to a different recording or use an unknown schema.")
    if not isinstance(data.get("reader"), str) or len(data["reader"]) > 120:
        raise ValueError("Enter a short reader label.")
    reader = data["reader"].strip()
    marks = data["marks"]
    if not isinstance(marks, list) or not marks or not reader:
        raise ValueError("Enter a reader and mark the starting block.")
    previous_time = -1
    previous_index = None
    for mark in marks:
        if not isinstance(mark, dict) or not isinstance(mark.get("passage_id"), str):
            raise ValueError("Each passage mark needs its passage ID.")
        index = matcher.indices.get(mark["passage_id"])
        at = checked_time(mark["at_s"], duration)
        if index is None or at <= previous_time or at >= duration:
            raise ValueError("Passage marks must be in the pilot range and in time order before the end.")
        if previous_index is not None and (index != previous_index + 1 or
                                          not matcher.consecutive(matcher.ids[previous_index], mark["passage_id"])):
            raise ValueError("Mark consecutive passages. Use a separate clip after a jump or restart.")
        previous_time, previous_index = at, index
    intervals = data.get("intervals", [])
    if not isinstance(intervals, list):
        raise ValueError("Invalid interval data.")
    for interval in intervals:
        if not isinstance(interval, dict):
            raise ValueError("Each interval needs a start and end.")
        start = checked_time(interval["start_s"], duration)
        end = checked_time(interval["end_s"], duration)
        if interval["kind"] not in INTERVAL_TYPES or start >= end:
            raise ValueError("Each interval needs a start and a later end.")
    return reader, marks, intervals
