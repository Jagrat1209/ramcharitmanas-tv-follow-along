"""PCM windows and the local whisper.cpp adapter used by replay and Suggest."""

import io
import json
import math
import uuid
import wave
from array import array
from dataclasses import dataclass
from urllib.request import ProxyHandler, Request, build_opener


WHISPER_PORT = 8767
QUIET_RMS = 90


class AudioError(RuntimeError):
    pass


def write_event(output, **event):
    print(json.dumps(event, ensure_ascii=False), file=output, flush=True)


def new_stream(recognizer):
    """Reset window history while keeping expensive model weights in memory."""
    return recognizer.stream() if hasattr(recognizer, "stream") else recognizer


def assess_window(recognizer, matcher, passage_id, window):
    """Shared inference path. Alignment works on audio, other adapters return text."""
    if hasattr(recognizer, "assess"):
        return recognizer.assess(matcher, passage_id, window)
    heard = recognizer.recognize(window)
    match, refrain = matcher.assess(passage_id, heard)
    return match, refrain, heard


@dataclass(frozen=True)
class AudioWindow:
    pcm: bytes
    rate: int
    channels: int
    end: float

    @property
    def duration(self):
        return len(self.pcm) / (2 * self.channels * self.rate)

    @property
    def start(self):
        return self.end - self.duration

    def trailing(self, seconds):
        size = round(seconds * self.rate) * self.channels * 2
        return AudioWindow(self.pcm[-size:], self.rate, self.channels, self.end)

    def level(self):
        # Check the newest audio. An overlapping window can contain older speech.
        size = 2 * self.channels * round(self.rate * 0.28)
        samples = array("h", self.pcm[-size:])
        return round(math.sqrt(sum(x * x for x in samples) / len(samples))) if samples else 0

    def wav(self):
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as output:
            output.setparams((self.channels, 2, self.rate, 0, "NONE", "not compressed"))
            output.writeframes(self.pcm)
        return buffer.getvalue()


class WhisperCpp:
    name = "whisper.cpp Hindi"

    def __init__(self, port=WHISPER_PORT):
        self.url = f"http://127.0.0.1:{port}"
        self.http = build_opener(ProxyHandler({}))

    def check(self):
        try:
            with self.http.open(f"{self.url}/health", timeout=2) as response:
                if json.load(response) == {"status": "ok"}:
                    return
        except (OSError, ValueError):
            pass
        raise AudioError(f"Whisper is unavailable at {self.url}. Start whisper-server with the multilingual model.")

    def recognize(self, window):
        """Accept a PCM window and return its recent transcribed text."""
        boundary = uuid.uuid4().hex
        fields = {
            "language": "hi", "translate": "false", "response_format": "verbose_json",
            "no_language_probabilities": "true", "temperature": "0", "temperature_inc": "0",
        }
        body = b"".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode("ascii")
            for key, value in fields.items()
        )
        body += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="window.wav"\r\n'
            f"Content-Type: audio/wav\r\n\r\n"
        ).encode("ascii") + window.wav() + f"\r\n--{boundary}--\r\n".encode("ascii")
        request = Request(
            f"{self.url}/inference", data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with self.http.open(request, timeout=5) as response:
                result = json.load(response)
            if result.get("task") != "transcribe":
                raise AudioError("Whisper did not return a transcription. Use the whisper-server version in the setup guide.")
            if str(result.get("language")).lower() not in ("hi", "hindi"):
                raise AudioError("Whisper did not transcribe in Hindi. Load a multilingual model and start with -l hi.")
            segments = [segment for segment in result["segments"]
                        if segment.get("no_speech_prob", 0) < 0.6]
            if not segments or float(segments[-1]["end"]) < window.duration - 0.9:
                return ""
            return " ".join(segment["text"] for segment in segments)
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
            raise AudioError(f"Whisper did not complete the local audio request ({error}).") from error
