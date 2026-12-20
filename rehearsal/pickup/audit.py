"""Shadow checks of extra cues on frozen V3 windows. No GPU, playback, or Paath state.
Each block is independently anchored for this diagnostic. Do not pool these with timed replays.
"""
from pathlib import Path
from collections import Counter
import json, sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(ROOT))
from alignment import TurnTiming, sung_opening, consonants, SUNG_HOLDS, PRINTED_PREFIX
from audio_sync import Matcher


def outcome(now, end, at, holds):
    if any(a <= now < b or a <= end < b for a,b in holds):
        return "refrain"
    if now < at:
        return "early"
    if end < at:
        return "pre_cue_audio"
    return "on_time" if now-at <= 2 else "late"


def audit(book, log, marks):
    events = [json.loads(row) for row in log.read_bytes().splitlines()]
    if events[-1]["event"] != "report":
        return
    cues = json.loads(marks.read_bytes())
    holds = [(r["start_s"],r["end_s"]) for r in cues.get("intervals",[])]
    # Only use the same recognized audio the original pass actually emitted.
    # No synthetic words, waveform peeking or transfer of clocks after a correction.
    anchor = cues["marks"][0]["passage_id"]
    times = {m["passage_id"]:m["at_s"] for m in cues["marks"]}
    clock = TurnTiming()
    votes = {}
    last = None
    for e in events:
        if e["event"]=="simulated_manual_correction" or e.get("correct"):
            anchor = e["passage_id"]
            clock = TurnTiming()
            last = None
            continue
        if e["event"]!="window" or book.availability(anchor)!="ready":
            continue
        i = book.indices[anchor]
        key = book.ids[i+1]
        if key not in times:
            continue
        expected = times[key]
        now, end = e["at_s"],e["end_s"]
        a, b = book.steps[anchor], book.steps[key]
        if e["stale"] or e.get("refrain"):
            clock = TurnTiming()
            last = None
            continue
        eligible = a["form"]==b["form"]=="चौपाई" and len(a["lines"])==2
        if eligible and clock.due is not None and now >= clock.due:
            votes.setdefault((key,"timer"),(outcome(now,now,expected,holds),round(now-expected,2),"clock"))
        if e["quiet"]:
            continue
        p = e.get("progress")
        if eligible and p and last != p:
            count = len(consonants("".join(book.verses[i])))
            split = len(consonants(PRINTED_PREFIX.sub("",a["lines"][0])))
            pos = round(p*count/100)
            if 0 < split < count:
                clock.add(end,(pos/split if pos<=split else 1+(pos-split)/(count-split))/2)
            last = p
        text = e["recognized"]
        phones = consonants(text)
        if len(phones)>=4 and any(phones[-4:]==s[j:j+4] for s in map(consonants,SUNG_HOLDS) for j in range(len(s)-3)):
            clock = TurnTiming()
            continue
        m = sung_opening(book,i,text,clock.near(end))
        if m:
            votes.setdefault((key,m.cue),(outcome(now,end,expected,holds),round(now-expected,2),text))
    for (key,kind),(verdict,lag,heard) in votes.items():
        yield [log.parent.name, log.stem, key, kind, verdict, lag, heard]


def main():
    book = Matcher(sorted(json.loads((ROOT/"passages.json").read_bytes())["passages"],key=lambda s:s["order"]))
    pairs = [(f,f.with_name("reader.marks.json")) for f in HERE.glob("?/v3-*.jsonl")]
    past = HERE.parent/"past-paaths"
    pairs += [(past/"timed"/("v3-"+f.name.split(".")[0]+".jsonl"),f) for f in past.glob("*.marks.json")]
    pairs += [(HERE.parent/"v3"/("v3-"+f.stem+".jsonl"),f.with_suffix(".marks.json"))
              for f in (HERE.parent/"previous-year/group.wav",HERE.parent/"reader-a/first-doha.wav",
                        HERE.parent/"reader-b/grandmother.wav")]
    rows = [row for log,marks in pairs for row in audit(book,log,marks)]
    print(Counter((r[3],r[4]) for r in rows))
    for row in rows:
        if row[0] in ("a","b") or row[4] in ("early","refrain"):
            print(*row)
    (HERE/"shadow.json").write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding="utf8")

if __name__=="__main__":
    main()
