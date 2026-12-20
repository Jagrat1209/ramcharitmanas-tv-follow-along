"""Simulate synchronous Windows inputs from A. No recognizer or real mic."""
import json, sys, time, wave
from pathlib import Path
import numpy as np
from bench import HERE, ROOT
sys.path.insert(0,str(ROOT))
from audio_input import AudioWindow
from mic_bank import MicBank


def read(name):
    with wave.open(str(HERE/"a"/name),"rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()),"<i2").copy()


class Feed:
    def __init__(self,x,cancel):
        self.x = x

    def __enter__(self):
        return self

    def __exit__(self,*args):
        pass

    def window(self,since):
        return AudioWindow(self.x[self.i-25600:self.i].tobytes(),16000,1,time.monotonic())


def probe(kind):
    main = read("reader.wav")
    room = read("simulated/reader-strong.wav")
    secondary = np.zeros_like(main)
    second = [(15.1,23),(31.83,40.25),(48.1,56.55)]
    inputs = {"primary":main,"room":room}
    if kind=="three":
        inputs["pickup"] = secondary
    if kind!="combined":
        for a,b in second:
            i,j = round(a*16000),round(b*16000)
            secondary[i:j] = main[i:j]
            main[i:j] = 0
    expected = "room" if kind=="drop" else "pickup" if kind=="three" else "primary"
    checks, accurate, wrong, changes = 0,0,[],0
    with MicBank(inputs,None,Feed) as bank:
        for t in np.arange(7.25,56.5,.4):
            for device in bank.mics.values():
                device.i = round(t*16000)
            bank.window(0)
            changes += int(bank.switched)
            if any(abs(t-edge)<.8 for pair in second for edge in pair):
                continue
            target = expected if any(a<=t<b for a,b in second) else "primary"
            checks += 1
            accurate += int(bank.selected==target)
            if bank.selected!=target:
                wrong.append([round(float(t),2),bank.selected,target])
    return dict(checks=checks,preferred=accurate,switches=changes,exceptions=wrong)


if __name__=="__main__":
    data = {k:probe(k) for k in ("combined","drop","three")}
    (HERE/"routing.json").write_text(json.dumps(data,indent=2),encoding="utf8")
    for k,stats in data.items():
        print(k,stats)

