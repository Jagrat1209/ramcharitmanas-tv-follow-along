"""PCM windows and the local whisper.cpp adapter used by replay and Suggest."""

import io
import json
import math
import atexit
import socket
import subprocess
import uuid
import wave
from array import array
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener


WHISPER_PORT = 8767
QUIET_RMS = 90


class AudioError(RuntimeError):
    pass


def write_event(output, **event):
    print(json.dumps(event, ensure_ascii=False), file=output, flush=True)


def carry_rhythm(stream, matcher, before, after):
    model = getattr(stream,"model",None)
    if not getattr(model,"timed_fallback",False) and getattr(model,"prediction",None) not in ("balanced","aggressive","very_aggressive"):
        return ()
    if matcher.indices[after] != matcher.indices[before]+1:
        return ()
    for item in (before,after):
        step = matcher.steps[item]
        if step["form"] != "चौपाई" or len(step["lines"]) != 2:
            return ()
    rhythm = stream.timing
    if model.timed_fallback:
        if rhythm.repeated or rhythm.paused or not rhythm.points:
            return ()
        if (rhythm.due and rhythm.period and len(rhythm.points)>=3
                and rhythm.points[-1][1]-rhythm.points[0][1]>=.09):
            return (*rhythm.recent,rhythm.period)[-4:]
    return rhythm.learned()


def new_stream(recognizer, recent=()):
    """Reset window history while keeping expensive model weights in memory."""
    stream = recognizer.stream() if hasattr(recognizer, "stream") else recognizer
    if recent and hasattr(stream,"timing"):
        stream.timing.recent = recent
    return stream


def break_audio(stream, quiet_end=None):
    """Keep the alternating-line estimate through quiet audio, never across a seek."""
    model = getattr(stream,"model",None)
    if getattr(model,"timed_fallback",False) or getattr(model,"prediction",None) in ("alternating","balanced","aggressive","very_aggressive"):
        if quiet_end is not None:
            stream.timing.quiet(quiet_end)
        stream.break_audio()
        return True
    return False


def is_quiet(recognizer, window, level):
    """Let the acoustic model distinguish a faint voice from a flat input."""
    if level >= QUIET_RMS:
        return False
    return not (level >= 24 and hasattr(recognizer, "faint_voice") and recognizer.faint_voice(window))


def publication_wait(match, age):
    """An early cue's safety margin includes time already spent decoding."""
    if match and match.cue == "paced_end":
        return max(0, .86 - age)
    if match and match.cue == "timed_end":
        return max(0, 1.05 - age)
    return match.delay if match else 0


def continuing_voice(previous, fresh):
    """Veto predictions during a breath, low-level background or input loss.

    Additional sound can veto a supported ending, never initiate a move.
    """
    if fresh.duration < .18 or fresh.end - previous.end < .65:
        return False
    minimum = max(QUIET_RMS, previous.level() * .24)
    return fresh.level() >= minimum and fresh.trailing(.10).level() >= QUIET_RMS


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

    request_timeout = 5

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
            with self.http.open(request, timeout=self.request_timeout) as response:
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


class LocalWhisper(WhisperCpp):
    """Start the bundled server for one listening session on a private loopback port."""

    def __init__(self, size, folder=None):
        if size not in ("base","small"):
            raise ValueError("Unknown local Whisper model.")
        tools = folder or Path(__file__).resolve().parent/"audio-tools"
        self.binary = tools/"whisper"/"Release"/"whisper-server.exe"
        self.weights = tools/f"ggml-{size}-q5_1.bin"
        self.name = f"Whisper {size.title()} · Hindi"

    def installed(self):
        return self.binary.is_file() and self.weights.is_file()

    @contextmanager
    def listening(self,canceled):
        if not self.installed():
            raise AudioError(f"{self.name} is missing on the laptop. Choose another model.")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
        super().__init__(port)
        command = [str(self.binary),"--host","127.0.0.1","--port",str(port),"-m",str(self.weights),
                   "-l","hi","--threads","4","--audio-ctx","256","--no-fallback","--no-gpu"]
        process = subprocess.Popen(command,cwd=self.binary.parent,stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))

        def close():
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        atexit.register(close)
        try:
            # Loading the weights happens before the local HTTP listener opens.
            if not canceled.wait(.65):
                try:
                    self.check()
                except AudioError:
                    if process.poll() is None and not canceled.wait(2):
                        try:
                            self.check()
                        except AudioError as error:
                            raise AudioError(f"{self.name} could not load. Check the laptop audio setup.") from error
                if not canceled.is_set() and process.poll() is not None:
                    raise AudioError(f"{self.name} could not start. Try Hindi alignment.")
            yield
        finally:
            close()
            atexit.unregister(close)
