"""Run a local, unconstrained streaming Hindi comparison on the same group clip."""
import json
import sys
from collections import deque
from datetime import datetime

from check_group import HERE, ROOT, GroupExcerpt, replay

sys.path.append(str(ROOT / "audio-tools" / "vosk-python"))
import vosk


class StreamingHindi:
    name = "Vosk Small Hindi 0.22"

    def check(self):
        vosk.SetLogLevel(-1)
        self.model = vosk.Model(str(ROOT / "audio-tools" / "vosk-model-small-hi-0.22"))

    def stream(self):
        return Session(self.model)


class Session:
    def __init__(self, model):
        self.asr = vosk.KaldiRecognizer(model, 16000)
        self.asr.SetWords(True)
        self.asr.SetPartialWords(True)
        self.processed = 0
        self.origin = None
        self.final_words = deque()

    def recognize(self, window):
        if window.channels != 1 or window.rate != 16000:
            raise ValueError("Use the 16 kHz mono test file.")
        if self.origin is None:
            self.origin = window.start
        first = round((window.start - self.origin) * window.rate)
        skip = max(0, self.processed - first)
        chunk = window.pcm[2*skip:]
        if not chunk:
            return ""
        self.processed += len(chunk) // 2
        if self.asr.AcceptWaveform(chunk):
            self.final_words.extend(json.loads(self.asr.Result()).get("result", []))
            partial = []
        else:
            partial = json.loads(self.asr.PartialResult()).get("partial_result", [])
        while self.final_words and self.final_words[0]["end"] <= window.start - self.origin:
            self.final_words.popleft()
        words = [w for w in [*self.final_words, *partial] if w["end"] > window.start - self.origin]
        if not words or self.origin + words[-1]["end"] < window.end - 1.0:
            return ""
        return " ".join(w["word"] for w in words)


if __name__ == "__main__":
    log = HERE / ("vosk-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".jsonl")
    print(log, flush=True)
    engine = StreamingHindi()
    result = replay(HERE / "group.wav", HERE / "group.marks.json", log,
                    GroupExcerpt(), engine, "tuning", model=engine.name)
    print(json.dumps(result, indent=2))
