"""Generate local derivative stress cases and acoustic frames, never Paath state."""
import json, subprocess, wave, sys
from pathlib import Path
import numpy as np
import sensitivity as probe
from sensitivity import HERE, sha256
BASE = HERE/"stress"
SPEEDS = {"fast":1.18,"slow":.84}
EXTRA = {k:BASE/(k+".wav") for k in (*SPEEDS,"insertions","echo")}
EXTRA["instruments"] = HERE/"b/simulated/reader-medium.wav"


def make():
    BASE.mkdir(exist_ok=True)
    with wave.open(str(HERE/"a/reader.wav")) as f:
        x = np.frombuffer(f.readframes(16000*62),"<i2")
    with wave.open(str(HERE/"b/reader.wav")) as f:
        ram = np.frombuffer(f.readframes(16000*40),"<i2")[38*16000:40*16000]
    original = json.loads((HERE/"a/reader.marks.json").read_bytes())
    for name in (*SPEEDS,"echo","insertions"):
        path = EXTRA[name]
        if path.exists() and path.with_suffix(".marks.json").exists():
            continue
        marks = [dict(m) for m in original["marks"][:4]]
        intervals = []
        if name in SPEEDS:
            speed = SPEEDS[name]
            ff = Path.home()/"AppData/Local/Programs/Stremio/ffmpeg.exe"
            pcm = subprocess.check_output([ff,"-v","error","-f","s16le","-ar","16000","-ac","1","-i","pipe:0",
                                           "-af",f"atempo={speed}","-f","s16le","pipe:1"],input=x.tobytes())
            for m in marks:
                m["at_s"] /= speed
        elif name=="echo":
            y=x.astype(float)
            for t,g in ((.07,.5),(.18,.23)):
                d=round(t*16000)
                y[d:]+=x[:-d]*g
            pcm=y.astype("<i2").tobytes()
        else:
            y=x.copy()
            for at,kind,extra in ((40.25,"refrain",(ram*.065).astype("<i2")),
                                  (23.,"repeat",x[15*16000:23*16000]),(15.,"pause",np.zeros(48000,dtype="<i2"))):
                d=len(extra)/16000
                y=np.insert(y,round(at*16000),extra)
                for m in marks:
                    if m["at_s"]>=at:
                        m["at_s"]+=d
                for h in intervals:
                    h["start_s"]+=d
                    h["end_s"]+=d
                intervals.insert(0,dict(kind=kind,start_s=at,end_s=at+d))
            pcm=y.tobytes()
        with wave.open(str(path),"wb") as f:
            f.setparams((1,2,16000,0,"NONE","")); f.writeframes(pcm)
        path.with_suffix(".marks.json").write_text(json.dumps(dict(original,reader="K9 stress "+name,
                  split="stress",marks=marks,intervals=intervals,audio_sha256=sha256(path)),indent=2),encoding="utf8")


if __name__=="__main__":
    make()
    probe.CLIPS = EXTRA
    probe.generate()
