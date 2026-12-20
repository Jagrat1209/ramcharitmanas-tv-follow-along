"""Local replays only. Timestamps estimated by ear, never used by the recognizer."""
from pathlib import Path
import sys, json
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
cases = {
    "a":(2596,[6.7,23.0,40.25,56.55,89.35,104.9],[(71,89.3)]),
    "b":(2610,[33.7,68.65,84,98.5,113.2],[(60.6,68.6)]),
}
def run(mode,levels):
    sys.path.insert(0,str(ROOT/"versions/paath-v2" if mode=="v2" else ROOT))
    from replay import replay, HindiAlignment, Matcher
    from recording_marks import sha256
    book = sorted(json.loads((ROOT/"passages.json").read_bytes())["passages"],key=lambda s:s["order"])
    matcher = Matcher(book)
    prediction = {"duet":"alternating","event":"balanced","predictive":"balanced","tune":"very_aggressive"}.get(mode,mode if mode not in ("v2","v3") else None)
    engine = HindiAlignment(ROOT/"audio-tools/indic-hi",**({"prediction":prediction} if prediction else {}))
    if mode in ("predictive","tune"):
        engine.timed_fallback = True
    label = "tune-final" if mode=="tune" else mode
    for level in levels:
        if level == "group":
            base = HERE.parent/"previous-year"
            log = HERE/f"{label}-group.jsonl"
            if log.exists() and json.loads(log.read_bytes().splitlines()[-1])["event"]=="report":
                continue
            print(replay(base/"group.wav",base/"group.marks.json",log,
                         matcher,engine,"tuning"),flush=True)
            continue
        if level not in ("clean","light","medium","strong"):
            raise ValueError("Use clean, light, medium, strong or group.")
        for name,(start,times,holds) in cases.items():
            base = HERE/name
            wav = base/("reader.wav" if level=="clean" else f"simulated/reader-{level}.wav")
            marks = wav.with_suffix(".marks.json")
            split = "tuning" if level=="clean" else "stress"
            data=dict(schema=1,reader="K9 "+name,split=split,confirmed=False,source="manual",
                      audio_sha256=sha256(wav),
                      marks=[dict(at_s=t,passage_id=matcher.ids[start+i]) for i,t in enumerate(times)],
                      intervals=[dict(kind="refrain",start_s=a,end_s=b) for a,b in holds])
            if not marks.exists():
                marks.write_text(json.dumps(data,indent=2),encoding="utf8")
            if json.loads(marks.read_bytes()) != data:
                raise ValueError("Check the cue sheet before scoring.")
            log=base/f"{label}-{level}.jsonl"
            if log.exists() and json.loads(log.read_bytes().splitlines()[-1])["event"]=="report":
                continue
            print(mode,name,level,flush=True)
            result=replay(wav,marks,log,matcher,engine,split)
            print(json.dumps(result),flush=True)

if __name__=="__main__":
    if sys.argv[1] not in ("v2","v3","duet","sensitive","safe","balanced","aggressive","event","predictive","tune"):
        raise ValueError("Unknown mode.")
    run(sys.argv[1],sys.argv[2:] or ["clean"])

