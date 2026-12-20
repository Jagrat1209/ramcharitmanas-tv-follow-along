"""Build a repeatable backing track from local Paath audio, then mix stress-test copies."""
import hashlib
import json
import math
import shutil
import tempfile
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BED = ROOT / "rehearsal" / "background" / "percussion.wav"
SOURCES = ("past-paaths/z0", "past-paaths/z3", "past-paaths/f5", "previous-year/group")
LEVELS = {"light": 18, "medium": 10, "strong": 4}
RATE = 16000


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda: f.read(1024 * 1024), b""):
            h.update(part)
    return h.hexdigest()


def wav_writer(path):
    out = wave.open(str(path), "wb")
    out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
    return out


def load(path):
    with wave.open(str(path), "rb") as f:
        if (f.getframerate(), f.getsampwidth(), f.getnchannels()) != (RATE, 2, 1):
            raise ValueError("Expected a 16 kHz mono PCM backing track.")
        return np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float)


def extract(samples, rng):
    """Emphasize bass drum and metallic transients. Estimate steady room noise separately."""
    size, hop = 1024, 256
    win = np.hanning(size)
    view = np.lib.stride_tricks.sliding_window_view
    padded = np.pad(samples, size)
    spec = np.fft.rfft(view(padded, size)[::hop] * win)
    power = np.abs(spec)
    along_time = np.median(view(np.pad(power, ((7,7),(0,0)), mode="edge"), 15, axis=0), axis=2)
    across_freq = np.median(view(np.pad(power, ((0,0),(7,7)), mode="edge"), 15, axis=1), axis=2)
    transient = across_freq**2 / (across_freq**2 + 4*along_time**2 + 1e-9)
    freq = np.fft.rfftfreq(size, 1/RATE)
    # Reduce the pitch and speech bands. Preserve the actual timing of clinks and drum hits.
    band = np.interp(freq, [0,40,150,260,500,3200,4600,8000], [0,.85,1,.25,.035,.04,1,1])
    hits = spec * transient * band
    floor = np.percentile(power, 20, axis=0)
    diffuse = floor * np.exp(2j*np.pi*rng.random(spec.shape))
    diffuse[:, :3] = 0
    hits += diffuse * (.42 * np.linalg.norm(hits)/max(1,np.linalg.norm(diffuse)))
    frames = np.fft.irfft(hits) * win / 1.5
    out = np.zeros_like(padded, dtype=float)
    for n, frame in enumerate(frames):
        out[n*hop:n*hop+size] += frame
    out = out[size:-size]
    return out / max(1, np.sqrt(np.mean(out**2)))


def build(path=BED):
    rng = np.random.default_rng(1848)
    segments, sources = [], []
    for name in SOURCES:
        raw = ROOT/"rehearsal"/(name+".wav")
        chunk = extract(load(raw), rng)
        # Fade through a short quiet interval at joins and on loop boundaries.
        fade = np.sin(np.linspace(0,np.pi/2,1600))**2
        chunk[:len(fade)] *= fade
        chunk[-len(fade):] *= fade[::-1]
        segments.append(chunk)
        sources.append(dict(source=name, sha256=digest(raw), frames=len(chunk)))
    audio = np.concatenate(segments)
    audio = np.tanh(audio/7)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wav_writer(path) as f:
        f.writeframes(np.rint(30000*audio).astype("<i2").tobytes())
    info = dict(method="Percussive mask and phase-randomized room floor v1", seed=1848,
                sources=sources, sha256=digest(path), rate=RATE, seconds=len(audio)/RATE)
    path.with_suffix(".json").write_text(json.dumps(info, indent=2), encoding="utf8")
    return info


def blocks(path):
    """Stream 16/48 kHz PCM with a centered antialias filter, preserving cue times."""
    with wave.open(str(path), "rb") as f:
        rate = f.getframerate()
        if f.getnchannels()!=1 or f.getsampwidth()!=2 or rate not in (RATE,3*RATE):
            raise ValueError("Expected a mono recording at 16 or 48 kHz.")
        if not f.getnframes():
            raise ValueError("The recording is empty.")
        kernel = np.sinc(np.arange(-30,31)*.31)*np.hanning(61)
        kernel /= kernel.sum()
        for start in range(0,f.getnframes(),rate*5):
            length = min(rate*5, f.getnframes()-start)
            padding = 30 if rate == 3*RATE else 0
            left = min(start,padding)
            f.setpos(start-left)
            count = min(length+left+padding, f.getnframes()-start+left)
            raw = np.frombuffer(f.readframes(count), "<i2").astype(float)
            if len(raw)!=count:
                raise ValueError("Incomplete WAV.")
            if padding:
                raw = np.pad(raw, (padding-left, length+left+padding-count))
                raw = np.convolve(raw, kernel, "valid")[::3]
            yield raw


def mix_track(original, folder, name, bed, offset):
    # One pass for whole-take RMS, one for output. Bound the sum of peaks for all copies
    # so the foreground level stays identical at all three settings.
    energy = noise_energy = peak = count = 0
    for x in blocks(original):
        noise = bed[(offset+count+np.arange(len(x))) % len(bed)]
        energy += np.sum(x*x)
        noise_energy += np.sum(noise*noise)
        count += len(x)
        peak = max(peak,np.abs(x).max())
    if energy < count or noise_energy <= 0:
        raise ValueError(f"{name} is silent. Check the microphone before mixing.")
    gains = {key: math.sqrt(energy/noise_energy)*10**(-db/20) for key,db in LEVELS.items()}
    gain = min(1.,31000/(peak + max(gains.values())*np.abs(bed).max()))
    from contextlib import ExitStack
    with ExitStack() as stack:
        outputs = {k:stack.enter_context(wav_writer(folder/f"{name}-{k}.wav")) for k in gains}
        pos = offset
        for x in blocks(original):
            y = bed[(pos+np.arange(len(x))) % len(bed)]
            pos += len(x)
            for k,out in outputs.items():
                out.writeframesraw(np.rint(gain*(x+y*gains[k])).astype("<i2").tobytes())
    return dict(input_sha256=digest(original), frames=count, common_gain=gain, background_gain=gains,
                files={k:dict(file=f"{name}-{k}.wav",sha256=digest(folder/f"{name}-{k}.wav")) for k in LEVELS})


def synthetic_bed():
    """Repeatable instrumental test backing for clones without private recordings."""
    rng = np.random.default_rng(1848)
    samples = rng.normal(0, 110, RATE*16)
    t = np.arange(RATE//4) / RATE
    for beat in range(64):
        start = beat * len(t)
        hit = rng.normal(size=len(t)) * 3000 * np.exp(-38*t)
        if beat % 2 == 0:
            hit += 9600*np.sin(2*np.pi*(105*t + 2.5*(1-np.exp(-32*t)))) * np.exp(-18*t)
        else:
            hit += 3400*np.sin(2*np.pi*3500*t) * np.exp(-28*t)
        samples[start:start+len(t)] += hit
    pcm = np.rint(samples).clip(-32768,32767).astype("<i2")
    return pcm.astype(float), dict(method="Synthetic percussion v1", seed=1848,
                                   rate=RATE, seconds=16, pcm_sha256=hashlib.sha256(pcm).hexdigest())


def render(folder, tracks, key, bed_path=BED):
    """Publish a complete set as a sibling of the original WAVs. Never replace a take."""
    out = folder/"simulated"
    if out.exists():
        return json.loads((out/"mix.json").read_bytes())
    if not tracks or any(name not in ("k9","room","reader") for name in tracks):
        raise ValueError("Unknown input.")
    if bed_path == BED and not BED.exists() and not BED.with_suffix(".json").exists():
        bed, provenance = synthetic_bed()
    else:
        bed = load(bed_path)
        provenance = json.loads(bed_path.with_suffix(".json").read_bytes())
        if provenance["sha256"] != digest(bed_path):
            raise ValueError("Backing file changed. Rebuild it before mixing.")
    offset = int(hashlib.sha256(key.encode()).hexdigest()[:12],16) % len(bed)
    required = 0
    for path in tracks.values():
        with wave.open(str(path),"rb") as f:
            required += math.ceil(f.getnframes()*RATE/f.getframerate())*2*len(LEVELS)
    if shutil.disk_usage(folder).free < required+100*1024**2:
        raise ValueError("Low disk space for background copies.")
    manifest = dict(schema=1, split="stress", simulated=True, parent=key, rate=RATE,
                    backing=provenance, start_frame=offset, input_to_background_db=LEVELS, tracks={})
    with tempfile.TemporaryDirectory(dir=folder,prefix=".mix-") as scratch:
        target = Path(scratch)/"output"
        target.mkdir()
        for name,path in tracks.items():
            manifest["tracks"][name] = mix_track(path,target,name,bed,offset)
        (target/"mix.json").write_text(json.dumps(manifest, indent=2),encoding="utf8")
        target.rename(out)
    return manifest


if __name__ == "__main__":
    print(build())

