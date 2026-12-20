"""Place isolated real chant windows at unrelated book positions to test accidental matches.
A position is a control, not a live event or an extra reader.
"""
import json,numpy as np
from sensitivity import CACHE,BOOK,CLIPS,HERE,load,HindiAlignment
from recording_marks import sha256


def probe():
    model = HindiAlignment()
    model.np = np
    model.prepare_vocabulary(np)
    samples = []
    for name in ("A","B"):
        _,holds,windows = load(CLIPS[name])
        with np.load(CACHE/(name+".npz")) as cache:
            assert str(cache["digest"])==sha256(CLIPS[name])
            for w,frame in zip(windows,cache["frames"]):
                if frame.any() and any(h["start_s"]<=w.start and w.end<=h["end_s"] for h in holds):
                    decoded = model.decode(frame)
                    if len(decoded[2])>=4:
                        samples.append((name,w,frame,decoded))
    choices = {"default":HindiAlignment.thresholds,"sensitive":HindiAlignment.sensitive_thresholds,
               "medium":(3.1,3.8,.90),"minimal":(1.8,1.8,.10)}
    false = {k:[] for k in choices}
    total=0
    for anchor in BOOK.ids:
        if BOOK.availability(anchor)!="ready":
            continue
        name,w,frame,decoded=samples[total%len(samples)]
        total+=1
        # The permissive setting is a superset for an isolated opening.
        model.thresholds = choices["minimal"]
        candidate = model.score_frames(BOOK,anchor,frame,window=w,decoded=decoded)[0]
        if not candidate or candidate.cue!="next_block":
            continue
        for tag,values in choices.items():
            model.thresholds = values
            m=model.score_frames(BOOK,anchor,frame,window=w,decoded=decoded)[0]
            if m and m.cue=="next_block":
                false[tag].append([anchor,name,round(w.end,3),m.score,m.other_score])
    counts={k:len(v) for k,v in false.items()}
    print(total,len(samples),counts)
    (HERE/"negative.json").write_text(json.dumps(dict(controls=total,source_windows=len(samples),
                counts=counts,settings=choices,proposals=false),indent=1),encoding="utf8")


if __name__=="__main__":
    probe()
