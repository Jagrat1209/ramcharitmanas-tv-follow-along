"""Isolated off-position chant challenge with synthetic near-end progress."""
from event_compare import BOOK, CACHE, CLIPS, load, HindiAlignment, sha256, np, json, HERE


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
    controls = [anchor for anchor in BOOK.ids if BOOK.availability(anchor)=="ready"]
    false = {mode:[] for mode in ("safe","balanced","aggressive")}
    for i,key in enumerate(controls):
        name,w,frame,decoded = samples[i%len(samples)]
        model.emissions = lambda _: frame
        model.decode = lambda _: decoded
        for mode in false:
            model.prediction = mode
            s = model.stream()
            s.progress,s.progress_at = 92,w.end-.6
            s.timing.due = w.end
            match = s.assess(BOOK,key,w)[0]
            if match:
                false[mode].append([key,name,round(w.end,3),match.cue,match.score,match.other_score])
    counts = {k:len(v) for k,v in false.items()}
    print(len(controls),len(samples),counts)
    (HERE/"event-holds.json").write_text(json.dumps(dict(controls=len(controls),windows=len(samples),
                counts=counts,proposals=false),indent=1),encoding="utf8")


if __name__=="__main__":
    probe()
