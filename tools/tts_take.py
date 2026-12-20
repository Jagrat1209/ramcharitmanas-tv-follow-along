"""Make a synthetic recitation of consecutive passages, with exact timings.

Test tool. Uses the Piper text-to-speech engine and a Hindi voice, both kept
inside the project folder (see tools/README.md). Run with the TTS environment:

    .venv-tts/bin/python -X utf8 tools/tts_take.py OUT_PREFIX --start baal-p0034-03 \
        --count 8 --voice pratham --slow 1.7 [--drop] [--repeat] [--refrain] [--pause] [--noise 12]

Writes OUT_PREFIX.wav (16 kHz mono) and OUT_PREFIX.truth.json, which lists
when each printed line starts and ends and where the disturbances are.
Spoken text is not singing: this checks the pipeline and its timing logic,
not how well the model hears a real Paath.
"""

import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np
try:
    from piper_tts import PiperVoice, SynthesisConfig
except ImportError:  # piper-tts before 1.9
    from piper import PiperVoice, SynthesisConfig

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from audio_sync import PRINTED_NUMBER, PRINTED_PREFIX, SYNC_FORMS  # noqa: E402

RATE = 16000
REFRAIN = ("मंगल भवन अमंगल हारी। द्रवउ सो दसरथ अजिर बिहारी॥",
           "दीन दयाल बिरिदु संभारी। हरहु नाथ मम संकट भारी॥")


def spoken(line):
    return PRINTED_NUMBER.sub("", PRINTED_PREFIX.sub("", line)).strip()


class Speaker:
    def __init__(self, voice, slow, seed):
        model = ROOT / "audio-tools" / "piper" / f"hi_IN-{voice}-medium.onnx"
        self.voice = PiperVoice.load(str(model))
        self.config = SynthesisConfig(length_scale=slow, noise_scale=0.6, noise_w_scale=0.7)
        self.random = np.random.default_rng(seed)

    def say(self, text):
        parts, rate = [], None
        for chunk in self.voice.synthesize(text, syn_config=self.config):
            parts.append(chunk.audio_float_array.astype("float32"))
            rate = chunk.sample_rate
        audio = np.concatenate(parts) if parts else np.zeros(0, "float32")
        # Resample to the 16 kHz the recognizer uses.
        positions = np.arange(int(len(audio) * RATE / rate)) * rate / RATE
        return np.interp(positions, np.arange(len(audio)), audio).astype("float32")


# Lines sung between passages that are not in the book (none of them is a
# known refrain or chant in alignment.py).
EXTRA = ("प्रेम सहित सब मिलकर गाओ", "मन में धीरज धर के गाओ", "सब मिल गाओ प्रेम से गाओ")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path)
    parser.add_argument("--start", required=True)
    parser.add_argument("--count", type=int, default=8)
    parser.add_argument("--voice", default="pratham")
    parser.add_argument("--second-voice", help="sing the second line of each passage in this voice "
                                               "(two singers alternating)")
    parser.add_argument("--second-slow", type=float, help="length scale for the second voice")
    parser.add_argument("--second-pitch", type=float, default=1.0,
                        help="raise the second voice by this factor (1.1 ≈ a similar but different singer)")
    parser.add_argument("--slow", type=float, default=1.7, help="Piper length scale; 1 is normal speech")
    parser.add_argument("--drop", action="store_true", help="mute 1.5 s of words in passages 2 and 5")
    parser.add_argument("--repeat", action="store_true", help="repeat the last line of passage 3")
    parser.add_argument("--refrain", action="store_true", help="sing मंगल भवन after each दोहा")
    parser.add_argument("--pause", action="store_true", help="4 s of silence before passage 6")
    parser.add_argument("--garble", action="store_true",
                        help="voice goes on but the words cannot be recognised: 3 s reversed in passages 2 and 6, "
                             "and the whole second line of passage 4")
    parser.add_argument("--garble-openings", action="store_true",
                        help="the first 3 s of passages 3, 4 and 7 cannot be recognised (played backwards)")
    parser.add_argument("--extra", action="store_true",
                        help="after each दोहा, three lines that are not in the book, then the text resumes")
    parser.add_argument("--noise", type=float, help="add background noise at this SNR in dB")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    steps = json.loads((ROOT / "passages.json").read_text(encoding="utf-8"))["passages"]
    steps.sort(key=lambda step: step["order"])
    first = next(i for i, step in enumerate(steps) if step["id"] == args.start)
    chosen = []
    for step in steps[first:]:
        if step["form"] not in SYNC_FORMS or not step.get("lines") or len(chosen) == args.count:
            break
        chosen.append(step)
    if len(chosen) < 2:
        raise SystemExit("Choose a start with at least two consecutive चौपाई/दोहा passages.")

    speaker = Speaker(args.voice, args.slow, args.seed)
    second = (Speaker(args.second_voice, args.second_slow or args.slow, args.seed + 1)
              if args.second_voice else speaker)
    audio, truth = [np.zeros(int(0.8 * RATE), "float32")], {"passages": [], "events": []}
    clock = 0.8

    def add(samples):
        nonlocal clock
        audio.append(samples)
        clock += len(samples) / RATE

    def silence(seconds):
        add(np.zeros(int(seconds * RATE), "float32"))

    for number, step in enumerate(chosen, start=1):
        if args.pause and number == 6:
            truth["events"].append({"kind": "pause", "start_s": round(clock, 3), "end_s": round(clock + 4, 3)})
            silence(4)
        entry = {"passage_id": step["id"], "form": step["form"], "lines": []}
        for index, line in enumerate(step["lines"]):
            samples = (second if index % 2 else speaker).say(spoken(line))
            if index % 2 and args.second_pitch != 1.0:
                positions = np.arange(0, len(samples) - 1, args.second_pitch)
                samples = np.interp(positions, np.arange(len(samples)), samples).astype("float32")
            if args.drop and number in (2, 5) and index == 0 and len(samples) > 3 * RATE:
                # Simulate words the recognizer misses: replace 1.5 s with faint hiss.
                cut = len(samples) // 2
                samples = samples.copy()
                samples[cut:cut + int(1.5 * RATE)] = speaker.random.normal(0, 0.003, int(1.5 * RATE))
                truth["events"].append({"kind": "dropped", "passage_id": step["id"],
                                        "start_s": round(clock + cut / RATE, 3),
                                        "end_s": round(clock + cut / RATE + 1.5, 3)})
            garble = None
            if args.garble and number in (2, 6) and index == 0 and len(samples) > 4 * RATE:
                garble = (len(samples) // 3, len(samples) // 3 + 3 * RATE)
            elif args.garble and number == 4 and index == 1:
                garble = (0, len(samples))
            elif args.garble_openings and number in (3, 4, 7) and index == 0:
                garble = (0, min(len(samples), 3 * RATE))
            if garble:
                # Singing goes on, but the words are unrecognisable: play them backwards.
                a, b = garble
                samples = samples.copy()
                samples[a:b] = samples[a:b][::-1]
                truth["events"].append({"kind": "garbled", "passage_id": step["id"],
                                        "start_s": round(clock + a / RATE, 3), "end_s": round(clock + b / RATE, 3)})
            entry["lines"].append({"start_s": round(clock, 3), "end_s": round(clock + len(samples) / RATE, 3)})
            add(samples)
            silence(0.45)
            if args.repeat and number == 3 and index == len(step["lines"]) - 1:
                start = clock
                add(samples)
                truth["events"].append({"kind": "repeat", "passage_id": step["id"],
                                        "start_s": round(start, 3), "end_s": round(clock, 3)})
                silence(0.45)
        truth["passages"].append(entry)
        if args.refrain and step["form"] == "दोहा" and number < len(chosen):
            start = clock
            for line in REFRAIN:
                add(speaker.say(spoken(line)))
                silence(0.4)
            truth["events"].append({"kind": "refrain", "start_s": round(start, 3), "end_s": round(clock, 3)})
        if args.extra and step["form"] == "दोहा" and number < len(chosen):
            start = clock
            for line in EXTRA:
                add(speaker.say(line))
                silence(0.4)
            truth["events"].append({"kind": "extra", "start_s": round(start, 3), "end_s": round(clock, 3)})
        silence(0.35)
    silence(3)

    track = np.concatenate(audio)
    if args.noise is not None:
        voice_power = float(np.mean(track[np.abs(track) > 0.01] ** 2))
        noise = speaker.random.normal(0, 1, len(track)).astype("float32")
        # Brown-ish noise is closer to a room than white hiss.
        noise = np.convolve(noise, np.ones(8, "float32") / 8, "same")
        noise *= np.sqrt(voice_power / 10 ** (args.noise / 10) / np.mean(noise ** 2))
        track = track + noise
        truth["noise_snr_db"] = args.noise
    track = np.clip(track / max(1.0, float(np.max(np.abs(track))) / 0.9), -1, 1)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(args.out.with_suffix(".wav")), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes((track * 32767).astype("<i2").tobytes())
    truth.update(voice=args.voice, slow=args.slow, duration_s=round(len(track) / RATE, 3))
    args.out.with_suffix(".truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{args.out.with_suffix('.wav').name}: {len(chosen)} passages, {truth['duration_s']:.0f} s, "
          f"events: {', '.join(e['kind'] for e in truth['events']) or 'none'}")


if __name__ == "__main__":
    main()
