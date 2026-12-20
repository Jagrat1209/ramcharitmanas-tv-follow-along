"""Offline pulse experiment. Outputs phrase times only, never passage suggestions."""
import json
import statistics
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RATE = 16000


def pulse(samples, prior):
    """Measure the repeating pattern of rising sound energy in just the past 8 s."""
    x = samples[-8*RATE:].astype(float)
    if len(x) < 4 * RATE:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(x, 640)[::160]
    spectrum = np.abs(np.fft.rfft(frames * np.hanning(640)))
    scaled = np.log1p(4 * spectrum / (1 + spectrum.mean(axis=0)))
    novelty = np.maximum(0, np.diff(scaled, axis=0)).mean(axis=1)
    smoothed = np.convolve(novelty, [1, 2, 3, 2, 1], mode="same")
    centered = smoothed - smoothed.mean()
    corr = np.correlate(centered, centered, mode="full")[len(centered)-1:]
    if corr[0] < 1e-8:
        return None
    corr = corr / corr[0]
    # Only consider a stable recurrence close to the current period.
    lo, hi = round(100 * prior * 0.88), round(100 * prior * 1.12)
    lag = int(np.argmax(corr[lo:hi+1])) + lo
    if corr[lag] < 0.30:
        return None
    return lag / 100, float(corr[lag])


def forecast(samples, start, reply, cycles=4):
    """Start with two manual taps and an assumed four cycles per phrase.
    Later marks and words are deliberately unavailable to this function.
    """
    if not 0 <= start < reply or cycles < 1 or not .5 < (reply-start)/cycles < 1.6:
        raise ValueError("Expected two consecutive starts and a plausible cycle count.")
    period = (reply-start) / cycles
    now = reply
    predictions = []
    while now < len(samples)/RATE:
        measured = pulse(samples[:int(now*RATE)], period)
        if measured is None:
            break
        period, confidence = measured
        next_time = now + period * cycles
        if next_time >= len(samples)/RATE:
            break
        predictions.append({"from_s": round(now, 3), "forecast_s": round(next_time, 3),
                            "pulse_s": period, "correlation": round(confidence, 3)})
        now = next_time
    return predictions


def compare(predictions, truth):
    errors = [round(p["forecast_s"] - t, 3) for p, t in zip(predictions, truth)]
    return {"later_phrase_starts": len(truth), "forecasts": len(predictions),
            "within_half_second": sum(abs(e) <= .5 for e in errors),
            "unpaired": abs(len(truth) - len(predictions)),
            "median_abs_error_s": round(statistics.median(map(abs, errors)), 3) if errors else None,
            "errors_s": errors}


def measure():
    with wave.open(str(HERE / "group.wav"), "rb") as clip:
        assert (clip.getframerate(), clip.getsampwidth(), clip.getnchannels()) == (RATE, 2, 1)
        samples = np.frombuffer(clip.readframes(clip.getnframes()), "<i2")
    cues = json.loads((HERE / "phrases.json").read_text(encoding="utf-8"))
    first, second = cues[2][0], cues[3][0]
    predictions = forecast(samples, first, second)
    # Compare a constant cadence using the same two taps.
    fixed = [{"forecast_s": float(t)} for t in np.arange(second + second - first, len(samples)/RATE, second-first)]
    truth = [t for t, _, _ in cues[4:]]
    return {"seed_s": [first, second], "cycles_per_phrase": 4, "audio": compare(predictions, truth),
            "fixed": compare(fixed, truth), "predictions": predictions}


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
