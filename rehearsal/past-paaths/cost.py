"""Measure wall time to analyze a single opening with two amounts of context."""
import json
import statistics
import time
from probe import HERE, ROOT, HindiAlignment, Matcher, AudioWindow, RATE, wave

def main():
    book = json.loads((ROOT/"passages.json").read_bytes())["passages"]
    matcher = Matcher(sorted(book,key=lambda x:x["order"]))
    model = HindiAlignment()
    model.check()
    rows = []
    for name in ("reader-a/first-doha", "reader-b/grandmother"):
        p = HERE.parent/name
        marks = json.loads(p.with_suffix(".marks.json").read_bytes())["marks"]
        with wave.open(str(p.with_suffix(".wav"))) as audio:
            for a,b in zip(marks,marks[1:]):
                for width in ((1.6,3.6) if len(rows)%4==0 else (3.6,1.6)):
                    model.window_seconds=width
                    end=b["at_s"]+1.4
                    audio.setpos(round((end-width)*RATE))
                    w=AudioWindow(audio.readframes(round(width*RATE)), RATE,1,end)
                    if not rows:
                        model.assess(matcher,a["passage_id"],w)
                    start=time.perf_counter()
                    match,_,_=model.assess(matcher,a["passage_id"],w)
                    elapsed=time.perf_counter()-start
                    rows.append(dict(clip=p.name,cue=b["at_s"],width=width,analysis_s=round(elapsed,4),
                                     opening=bool(match and match.cue=="next_block")))
    data={}
    for width in (1.6,3.6):
        runs=[r for r in rows if r["width"]==width]
        data[width]=dict(median_s=statistics.median(r["analysis_s"] for r in runs),
                         openings=sum(r["opening"] for r in runs),
                         by_two_seconds=sum(r["opening"] and r["analysis_s"]<=.6 for r in runs))
    print(json.dumps(dict(summary=data,samples=rows),indent=2))

if __name__=="__main__":
    main()
