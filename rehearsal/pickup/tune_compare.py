"""Isolated K9 diagnostics using identical candidate windows and cached logits."""
from event_compare import BOOK, CACHE, CLIPS, EXTRA, HERE, HindiAlignment, load, np, json, run, sha256
from event_results import summary
from audio_input import AudioWindow, break_audio, is_quiet


def masked_returns():
    """Diagnostic only. Give the correct pace, mute the decoder and keep real K9 pitch."""
    rows = []
    for name in ("A","B"):
        marks,_,windows = load(CLIPS[name])
        for mark in marks[1:]:
            i = BOOK.indices[mark["passage_id"]]-1
            if any(BOOK.steps[BOOK.ids[j]]["form"]!="चौपाई" for j in (i,i+1)):
                continue
            at = mark["at_s"]
            probe = [w for w in windows if -1.25<=w.end-at<=1.5]
            rms = np.std(np.frombuffer(b"".join(w.pcm for w in probe),dtype="<i2"))
            for mode in ("aggressive","very_aggressive"):
                engine = HindiAlignment(prediction=mode,timed_fallback=False)
                engine.np = np
                engine.emissions = lambda _:np.zeros((79,1))
                engine.decode = lambda _:("",[],[])
                for gain in (1,min(1,55/max(rms,1))):
                    stream = engine.stream()
                    stream.timing.add(at-1.3,.92)
                    stream.timing.due = at
                    row = dict(take=name,mark=at,mode=mode,gain=round(gain,5),cue=None)
                    rows.append(row)
                    for w in probe:
                        pcm = (np.frombuffer(w.pcm,dtype="<i2")*gain).astype("<i2")
                        q = AudioWindow(pcm.tobytes(),16000,1,w.end)
                        if is_quiet(engine,q,q.level()):
                            break_audio(stream,q.end)
                            continue
                        match = stream.assess(BOOK,BOOK.ids[i],q)[0]
                        if match:
                            row.update(cue=match.cue,audio_offset=round(w.end-at,3),level=q.level())
                            break
    (HERE/"tune-masked.json").write_text(json.dumps(rows,indent=2),encoding="utf8")
    print("Decoder masked",len(rows),[row for row in rows if row["cue"]])


def holds(engine,windows,frames,intervals):
    """Give each chant window a spurious high-confidence ending and a due time."""
    result = dict(windows=0, false=0, melody=0)
    for w,frame in zip(windows,frames,strict=True):
        if not frame.any() or not any(h["start_s"]<=w.start and w.end<=h["end_s"] for h in intervals):
            continue
        result["windows"] += 1
        stream = engine.stream()
        stream.timing.add(w.end-1.3,.94)
        stream.timing.due = w.end-.65
        engine.emissions = lambda _: frame
        match = stream.assess(BOOK,BOOK.ids[2596],w)[0]
        if match:
            result["false"] += 1
            result["melody"] += int(match.cue.startswith("tune_"))
    return result


def compare():
    data = {}
    for k,path in {**CLIPS,**EXTRA}.items():
        _,intervals,windows = load(path)
        with np.load(CACHE/(k+".npz")) as cache:
            assert cache["digest"]==sha256(path)
            assert np.allclose(cache["ends"],[w.end for w in windows])
            frames = cache["frames"]
        row = data[k] = {}
        for mode in ("aggressive","very_aggressive"):
            if k in ("A","B"):
                engine = HindiAlignment(prediction=mode)
                engine.np = np
                engine.prepare_vocabulary(np)
                row[mode+"_chant"] = holds(engine,windows,frames,intervals)
            for toggle in (False,True):
                label = mode+("_on" if toggle else "_off")
                trial = run(path,frames,mode,timed_fallback=toggle)
                result = row[label] = trial["report"]
                result["proposals"] = [{key:e[key] for key in ("cue","correct","at_s","delay_s")}
                                       for e in trial["events"] if e["event"]=="proposal"]
        print(k,*[(x["within_2s"],x["false_advances"],x["early_advances"],
                  [e["cue"] for e in x["proposals"] if e["cue"].startswith("tune_")])
                 if "proposals" in x else x for x in row.values()])
    (HERE/"tune-comparison.json").write_text(json.dumps(data,indent=2),encoding="utf8")


def timed():
    data = {mode:summary(mode) for mode in ("v2","aggressive","tune-final")}
    data["group"] = json.loads((HERE/"tune-final-group.jsonl").read_bytes().splitlines()[-1])
    assert data["group"]["event"]=="report"
    (HERE/"tune-timed.json").write_text(json.dumps(data,indent=2),encoding="utf8")
    for mode,trial in data.items():
        print(mode,trial["within_2s"],trial["false_advances"],trial.get("median_s"))


if __name__=="__main__":
    import sys
    if "--timed" in sys.argv:
        timed()
    elif "--masked" in sys.argv:
        masked_returns()
    else:
        compare()

