"""Save the live Paath as short labelled clips, for training a better recogniser.

While Suggest or Auto listens to a microphone, the audio of each passage is
saved as its own small file, with the printed text and what is known about
its timing:

    training-data/<session>/clips/0001_baal-p0034-03.wav
    training-data/<session>/manifest.jsonl     one line of JSON per clip

The clip runs from LEAD seconds before the passage appeared on the TV until
the TV left it, so it holds the whole passage plus a little of its
neighbours. Each manifest line gives the passage's lines (the correct text),
the neighbouring text, the lead, how the TV arrived and left (recognised
words, pace, singer change, or the operator), and every point the tracker
located: (seconds into the clip, share of the passage). Use those with a
forced aligner to cut exact line boundaries.

When the operator goes back right after a move, both clips around that move
are marked "reject": their boundaries are wrong.

Format: 16 kHz mono, 8-bit μ-law WAV (format 7), about 1 MB a minute,
readable by ffmpeg, sox, Audacity and soundfile, or by tools/training_clips.py.
Silent clips and clips under 2 s are not kept. Set PAATH_TRAINING_CLIPS=0 to
turn recording off.
"""

import json
import os
import queue
import socket
import struct
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

RATE = 16000
LEAD = 1.5          # seconds kept from before the passage appeared
LONGEST = 150.0     # a passage held longer than this (a break) is cut here
SHORTEST = 2.0
QUIET = 0.15        # keep only clips with at least this share of voiced audio
REJECT_WITHIN = 30.0


def enabled():
    return os.environ.get("PAATH_TRAINING_CLIPS", "1") != "0"


def mu_law(samples):
    """Float samples in -1..1 to 8-bit G.711 μ-law bytes."""
    x = np.clip(samples, -1, 1) * 32635
    sign = np.where(x < 0, 0x80, 0).astype(np.uint8)
    magnitude = np.minimum(np.abs(x).astype(np.int32) + 0x84, 0x7FFF)
    exponent = np.floor(np.log2(magnitude)).astype(np.int32) - 7
    mantissa = (magnitude >> (exponent + 3)) & 0x0F
    return (~(sign | (exponent << 4) | mantissa) & 0xFF).astype(np.uint8).tobytes()


def from_mu_law(data):
    """8-bit G.711 μ-law bytes to float samples."""
    u = ~np.frombuffer(data, np.uint8).astype(np.int32) & 0xFF
    exponent, mantissa = (u >> 4) & 0x07, u & 0x0F
    magnitude = ((mantissa << 3) + 0x84 << exponent) - 0x84
    return np.where(u & 0x80, -magnitude, magnitude).astype("float32") / 32768


def write_mu_law_wav(path, data):
    fmt = struct.pack("<HHIIHHH", 7, 1, RATE, RATE, 1, 8, 0)
    body = (b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
            + b"fact" + struct.pack("<II", 4, len(data))
            + b"data" + struct.pack("<I", len(data)) + data + (b"\0" if len(data) % 2 else b""))
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


def read_mu_law_wav(path):
    raw = Path(path).read_bytes()
    at = raw.index(b"data") + 8
    size = struct.unpack("<I", raw[at - 4:at])[0]
    return from_mu_law(raw[at:at + size])


class Recorder:
    """Called from the audio worker (feed) and under the recital lock (passage).
    Writing happens on a separate thread so the tracker never waits for disk."""

    def __init__(self, root, matcher):
        self.root = Path(root)
        self.matcher = matcher
        self.lock = threading.Lock()
        self.queue = queue.Queue()
        self.session = None
        self.number = 0
        self.saved = 0
        self.saved_bytes = 0
        self.history = []  # (left at, clip name) of recent clips, for corrections
        self.clip = None
        self.lead = []     # recent (end time, μ-law bytes) pieces, about LEAD seconds
        self.writer = threading.Thread(target=self.write_loop, name="training-clips", daemon=True)
        self.writer.start()

    # --- audio -------------------------------------------------------------
    def feed(self, samples, end, voiced):
        data = mu_law(samples)
        with self.lock:
            self.lead.append((end, data))
            while self.lead and end - self.lead[0][0] > LEAD:
                self.lead.pop(0)
            clip = self.clip
            if clip is None or clip["full"]:
                return
            clip["audio"].append(data)
            clip["bytes"] += len(data)
            clip["voiced"] += voiced * len(data)
            if clip["bytes"] >= LONGEST * RATE:
                clip["full"] = True

    # --- passages ----------------------------------------------------------
    def start(self, passage_id, mic=None):
        with self.lock:
            if self.session is None:
                stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
                host = "".join(c for c in socket.gethostname() if c.isalnum())[:16] or "pc"
                self.session = self.root / f"{stamp}_{host}"
            self.mic = mic
            self.begin(passage_id, "start", time.monotonic(), lead=False)

    def passage(self, passage_id, entered_by, now=None):
        """The TV moved. Close the open clip and start the next one."""
        now = time.monotonic() if now is None else now
        with self.lock:
            if self.clip is None:
                return
            back = entered_by == "operator_back"
            self.close(entered_by, now, reject=back)
            if back:
                # The clip before the wrong move ended too early as well.
                rejects = [name for left, name in self.history[-2:-1] if now - left <= REJECT_WITHIN]
                if rejects:
                    self.queue.put(("event", {"event": "correction", "reject": rejects,
                                              "at_utc": datetime.now(timezone.utc).isoformat()}))
            self.begin(passage_id, entered_by, now)

    def stop(self, now=None):
        with self.lock:
            if self.clip is not None:
                self.close("stopped", time.monotonic() if now is None else now)
            self.clip = None

    def located(self, at, fraction):
        with self.lock:
            if self.clip is not None:
                self.clip["located"].append((round(at - self.clip["t0"], 2), round(fraction, 3)))

    def begin(self, passage_id, entered_by, now, lead=True):
        pieces = [data for _, data in self.lead] if lead else []
        lead_s = sum(map(len, pieces)) / RATE
        self.clip = {"passage_id": passage_id, "entered_by": entered_by, "shown_at": now,
                     "t0": now - lead_s, "lead_s": round(lead_s, 2), "audio": list(pieces),
                     "bytes": sum(map(len, pieces)), "voiced": 0, "full": False, "located": [],
                     "utc": datetime.now(timezone.utc).isoformat()}

    def close(self, left_by, now, reject=False):
        clip, self.clip = self.clip, None
        duration = clip["bytes"] / RATE
        if duration < SHORTEST or clip["voiced"] < QUIET * max(1, clip["bytes"] - clip["lead_s"] * RATE):
            return
        self.number += 1
        name = f"{self.number:04d}_{clip['passage_id']}.wav"
        self.history = (self.history + [(now, name)])[-4:]
        index = self.matcher.indices.get(clip["passage_id"])
        step = self.matcher.steps.get(clip["passage_id"], {})
        ids = self.matcher.ids
        neighbour = lambda i: (" ".join(self.matcher.steps[ids[i]].get("lines") or [])
                               if index is not None and 0 <= i < len(ids) else None)
        record = {
            "clip": f"clips/{name}", "passage_id": clip["passage_id"], "kand": step.get("kand"),
            "form": step.get("form"), "lines": step.get("lines"), "previous_text": neighbour((index or 0) - 1),
            "next_text": neighbour((index or 0) + 1), "duration_s": round(duration, 2), "lead_s": clip["lead_s"],
            "shown_for_s": round(now - clip["shown_at"], 2), "entered_by": clip["entered_by"], "left_by": left_by,
            "truncated": clip["full"], "located": clip["located"], "mic": self.mic, "started_utc": clip["utc"],
            "rate": RATE, "encoding": "mu-law",
        }
        if reject:
            record["reject"] = "operator went back: the move into this passage was wrong"
        self.queue.put(("clip", name, b"".join(clip["audio"]), record))

    # --- disk --------------------------------------------------------------
    def write_loop(self):
        while True:
            item = self.queue.get()
            try:
                folder = self.session / "clips"
                folder.mkdir(parents=True, exist_ok=True)
                if item[0] == "clip":
                    _, name, data, record = item
                    write_mu_law_wav(folder / name, data)
                    line = record
                    self.saved += 1
                    self.saved_bytes += len(data) + 58
                else:
                    line = item[1]
                with (self.session / "manifest.jsonl").open("a", encoding="utf-8") as manifest:
                    manifest.write(json.dumps(line, ensure_ascii=False) + "\n")
            except OSError:
                pass  # a full or locked disk must never stop the Paath
            finally:
                self.queue.task_done()

    def summary(self):
        return {"clips": self.saved, "megabytes": round(self.saved_bytes / 1e6, 1),
                "folder": str(self.session.relative_to(self.root.parent)) if self.session else None}
