"""Identical acoustic evidence across confidence settings. Offline diagnostic only."""
import io, json, sys, wave
from bench import ROOT,HERE
sys.path.insert(0,str(ROOT))
import numpy as np
from audio_input import AudioWindow, is_quiet
from audio_sync import Matcher
from alignment import HindiAlignment
from recording_marks import sha256, load_marks
from replay import ReplayTrial

CACHE = HERE/".frames"
BOOK = Matcher(sorted(json.loads((ROOT/"passages.json").read_bytes())["passages"],key=lambda s:s["order"]))
CLIPS = {"A":HERE/"a/reader.wav", "B":HERE/"b/reader.wav", "group":HERE.parent/"previous-year/group.wav",
         "gap":HERE/"missing/muted-second.wav", "other":HERE/"missing/muted-first.wav"}
HOP = .60
AGE = .50

def load(path):
    with wave.open(str(path),"rb") as f:
        assert f.getframerate()==16000 and f.getnchannels()==1 and f.getsampwidth()==2
        pcm = f.readframes(f.getnframes())
    duration = len(pcm)/32000
    _, marks, holds = load_marks(path.with_suffix(".marks.json"),path,duration,BOOK)
    # The first marked position is the operator's starting cue.
    windows = [AudioWindow(pcm[i-51200:i],16000,1,i/32000)
               for i in range(round(marks[0]["at_s"]*32000)+51200,len(pcm)+1,round(HOP*32000))]
    return marks,holds,windows

def generate():
    CACHE.mkdir(exist_ok=True)
    engine = HindiAlignment()
    engine.check()
    for name,path in CLIPS.items():
        target = CACHE/(name+".npz")
        if target.exists():
            continue
        _,_,windows = load(path)
        frames = []
        for w in windows:
            frames.append(None if is_quiet(engine,w,w.level()) else engine.emissions(w))
        shape = next(x.shape for x in frames if x is not None)
        np.savez(target,digest=sha256(path),ends=[w.end for w in windows],
                 frames=np.stack([x if x is not None else np.zeros(shape,dtype=np.float32) for x in frames]))
        print(name,len(frames),flush=True)

RULES = {
    "default":HindiAlignment.thresholds,
    "small":(3.45,4.35,1.15),
    "medium":(3.1,3.8,.90),
    "large":(2.8,3.3,.70),
    "very_low":(2.5,2.9,.50),
    "floor_probe":(2.0,2.3,.25),
    "sensitive":HindiAlignment.sensitive_thresholds,
    "minimal":(1.8,1.8,.10),
}


def score(marks,holds,windows,frames,limits):
    model = HindiAlignment()
    model.np = np
    model.prepare_vocabulary(np)
    model.thresholds = limits
    stream = None
    trial = ReplayTrial(marks,holds,BOOK)
    log = io.StringIO()
    for w,frame in zip(windows,frames):
        trial.catch_up(w.end,log)
        if w.start < trial.since-.0001 or not frame.any():
            stream = None
            continue
        if stream is None:
            stream = model.stream()
        model.emissions = lambda _:frame
        match,_,_ = stream.assess(BOOK,trial.current,w)
        anchor = trial.anchor
        trial.catch_up(w.end+AGE,log)
        if anchor == trial.anchor:
            trial.observe(match,w.end+AGE,w,AGE,log)
        if anchor != trial.anchor:
            stream = None
    report = trial.report("stress",[])
    events = [json.loads(s) for s in log.getvalue().splitlines()]
    return dict(report=report,events=events)


def loop_ending(marks,holds,windows,frames):
    """Copy the last four seconds of A's first line twice, with a short pause.

    This is an artificial sequence of model windows. No extra audio is decoded.
    """
    end = 15.1
    cut = next(i for i,w in enumerate(windows) if w.end>end)
    indexes = list(range(cut)) + [None]*5 + list(range(cut-7,cut))*2 + list(range(cut,len(windows)))
    shifted, outputs = [], []
    for i,j in enumerate(indexes):
        w = windows[0 if j is None else j]
        shifted.append(AudioWindow(w.pcm,w.rate,w.channels,windows[0].end+i*HOP))
        outputs.append(np.zeros_like(frames[0]) if j is None else frames[j])
    start = windows[cut].end
    extra = 19*HOP
    marks = [dict(m,at_s=m["at_s"]+extra) if m["at_s"]>end else m for m in marks]
    holds = [dict(h,start_s=h["start_s"]+extra,end_s=h["end_s"]+extra) for h in holds]
    holds += [dict(kind="pause",start_s=start,end_s=start+5*HOP),
              dict(kind="repeat",start_s=start+5*HOP,end_s=start+extra)]
    return marks,holds,shifted,outputs


def sweep():
    runs = {}
    for name,path in CLIPS.items():
        cache = CACHE/(name+".npz")
        if not cache.exists():
            continue
        marks,holds,windows = load(path)
        with np.load(cache) as data:
            assert str(data["digest"])==sha256(path)
            assert np.array_equal(data["ends"],[w.end for w in windows])
            frames = data["frames"]
        variants = {name:(marks,holds,windows,frames)}
        if name=="A":
            variants["repeat"] = loop_ending(marks,holds,windows,frames)
        for label,case in variants.items():
            runs[label] = {}
            for policy,limits in RULES.items():
                run = score(*case,limits)
                runs[label][policy] = run
                r = run["report"]
                print(label,policy,r["within_2s"],r["late"],r["never_proposed_in_transition"],
                      r["false_advances"],r["early_advances"],r["false_during"]["refrain"],r["delay_s_median"],flush=True)
    result = dict(hop=HOP,simulated_cost=AGE,thresholds=RULES,runs=runs)
    (HERE/"sensitivity.json").write_text(json.dumps(result,indent=2),encoding="utf8")


if __name__=="__main__":
    if "generate" in sys.argv:
        generate()
    else:
        sweep()

