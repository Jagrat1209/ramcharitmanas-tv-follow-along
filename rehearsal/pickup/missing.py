"""Counterfactual loss of an alternating line, using the opening of A.
This edits a copy. The reader is monaural, so we cannot isolate overlapping singers.
"""
from bench import HERE, ROOT, cases
from pathlib import Path
import sys, wave, json
sys.path.insert(0,str(ROOT))
from replay import replay, Matcher, HindiAlignment
from recording_marks import sha256


def prepare(fade):
    source = HERE/"a/reader.wav"
    with wave.open(str(source),"rb") as w:
        rate = w.getframerate()
        pcm = bytearray(w.readframes(rate*56))
        params = w.getparams()
    # Three two-line blocks. Stop before the doha. Test two returns.
    for a,b,c in zip(cases["a"][1][:3], [15.10,31.83,48.1],cases["a"][1][1:4]):
        start,stop = (b,c) if fade=="second" else (a,b)
        i,j = int(start*rate)*2,min(len(pcm),int(stop*rate)*2)
        pcm[i:j] = bytes(j-i)
    folder = HERE/"missing"
    folder.mkdir(exist_ok=True)
    target = folder/f"muted-{fade}.wav"
    with wave.open(str(target),"wb") as w:
        w.setparams(params)
        w.writeframes(pcm)
    marks = json.loads(source.with_suffix(".marks.json").read_bytes())
    marks.update(split="stress",reader="K9 A muted "+fade,marks=marks["marks"][:3],
                 intervals=[],audio_sha256=sha256(target))
    path = target.with_suffix(".marks.json")
    path.write_text(json.dumps(marks,indent=2),encoding="utf8")
    return target,path


if __name__=="__main__":
    matcher = Matcher(sorted(json.loads((ROOT/"passages.json").read_bytes())["passages"],key=lambda p:p["order"]))
    engine = HindiAlignment(ROOT/"audio-tools/indic-hi",prediction="alternating")
    for fade in ("second","first"):
        wav,marks = prepare(fade)
        log = wav.with_suffix(".jsonl")
        if log.exists():
            continue
        print(fade, replay(wav,marks,log,matcher,engine,"stress"),flush=True)

