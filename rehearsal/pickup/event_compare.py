"""Paired diagnostic. Same model frames and assumed inference cost in all arms."""
from sensitivity import BOOK, CACHE, CLIPS, load, AGE, ReplayTrial, HindiAlignment, sha256, np, io, json, HERE
from event_stress import EXTRA
from audio_input import break_audio, carry_rhythm, publication_wait, continuing_voice, AudioWindow, new_stream
import wave
from unittest.mock import patch
from alignment import TurnTiming, AlignmentStream


class NoClock(TurnTiming):
    def add(self,now,position):
        pass


def compare_timing(path,frames):
    # Keep the same acoustic evidence and change one decision aid at a time.
    with patch("alignment.TurnTiming",NoClock):
        words = run(path,frames,"balanced")
        with patch.object(AlignmentStream,"limits",lambda self,*_:self.model.thresholds):
            strict = run(path,frames,"balanced")
    with patch.object(TurnTiming,"learned",lambda self:()):
        local = run(path,frames,"balanced")
    return dict(strict_words=strict,adaptive_words=words,local_time=local)


def run(path, frames, mode, routes=None, timed_fallback=False):
    marks,holds,windows = load(path)
    with wave.open(str(path)) as f:
        pcm = f.readframes(f.getnframes())
    engine = HindiAlignment(prediction=mode,timed_fallback=timed_fallback)
    engine.np = np
    engine.prepare_vocabulary(np)
    log = io.StringIO()
    trial = ReplayTrial(marks,holds,BOOK)
    stream, recent, anchor = None, (), 0
    suggestions = {}
    busy_until = 0
    for i,(w,frame) in enumerate(zip(windows,frames,strict=True)):
        if w.end < busy_until:
            continue
        trial.catch_up(w.end,log)
        if trial.anchor != anchor:
            stream, recent, anchor = None, (), trial.anchor
        if w.start < trial.since-.0001:
            continue
        if stream is None:
            stream = new_stream(engine,recent)
            recent = ()
        if routes:
            w,quality,switched,source = routes[i]
            if switched and not break_audio(stream):
                stream = new_stream(engine)
            stream.input_quality = quality
            pcm = source
        quiet = not frame.any()
        if quiet:
            if not break_audio(stream,w.end):
                stream = None
            match,hold,at = None,False,w.end
        else:
            engine.emissions = lambda _:frame
            match,hold,_ = stream.assess(BOOK,trial.current,w)
            at = busy_until = w.end+AGE+publication_wait(match,AGE)
        if match and match.cue in ("timed_end","paced_end"):
            last = min(len(pcm)//2,int(at*16000))
            fresh = AudioWindow(pcm[2*max(round(w.end*16000),last-5120):2*last],16000,1,last/16000)
            if not continuing_voice(w,fresh):
                match,stream = None,None
        trial.catch_up(at,log)
        if trial.anchor != anchor:
            continue
        if stream and stream.recovery:
            target = stream.recovery[0]
            suggestions[(trial.anchor,target)] = marks[trial.truth_at(at)]["passage_id"] == target
        before = trial.current
        if stream and not match and not hold:
            match = stream.estimate(BOOK,before,at)
        trial.observe(match,at,w,0 if quiet else AGE,log)
        if trial.anchor != anchor:
            recent = carry_rhythm(stream,BOOK,before,trial.current)
            stream,anchor = None,trial.anchor
    return dict(report=trial.report("stress",[]),suggestions=list(suggestions.values()),
                events=[json.loads(s) for s in log.getvalue().splitlines()])


if __name__=="__main__":
    data = {}
    for name,path in {**CLIPS,**EXTRA}.items():
        with np.load(CACHE/(name+".npz")) as cache:
            assert cache["digest"] == sha256(path)
            frames = cache["frames"]
            assert np.allclose(cache["ends"],[w.end for w in load(path)[2]])
        data[name] = compare_timing(path,frames)
        row = [name]
        for mode in ("guarded","safe","balanced","aggressive"):
            result = data[name][mode] = run(path,frames,mode)
            r = result["report"]
            row.append(f'{r["within_2s"]}/{r["transitions"]}f{r["false_advances"]}h{r["within_500ms"]}')
        print(*row,flush=True)
    (HERE/"event-grid.json").write_text(json.dumps(data,indent=2),encoding="utf8")
