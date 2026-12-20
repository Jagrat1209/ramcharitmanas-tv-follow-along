"""What if we acted on short consonant runs? Diagnostic on fixed V3 transcripts.
Use labels ONLY to reset the anchor before each block and count premature votes.
One vote per threshold / block. This is an optimistic test, not a runtime matcher.
"""
import json
import sys
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from alignment import consonants, HOLDS
from audio_sync import Matcher


def longest(heard, reference):
    # Require the start of the next passage. Search every offset for a repeat.
    return max((n for n in range(1,min(8,len(heard),len(reference))+1)
                if reference[:n] in [heard[i:i+n] for i in range(len(heard)-n+1)]), default=0)


def simulate(matcher, log, cues):
    events = [json.loads(line) for line in log.read_text("utf8").splitlines()]
    if events[-1]["event"] != "report":
        raise ValueError("Incomplete run")
    marks = json.loads(cues.read_bytes())["marks"]
    for a,b in zip(marks, marks[1:]):
        anchor = a["passage_id"]
        if matcher.availability(anchor) != "ready":
            continue
        idx = matcher.indices[anchor]
        opening = consonants("".join(matcher.verses[idx+1]))[:8]
        rivals = [consonants("".join(matcher.verses[i])) for i in matcher.nearby(idx) if i != idx+1]
        rivals += [consonants(x) for x in HOLDS]
        votes = {}
        for e in events:
            if e["event"] != "window" or e["stale"] or e["quiet"]:
                continue
            if e["start_s"] < a["at_s"] or e["at_s"] > b["at_s"]+2:
                continue
            n = longest(consonants(e["recognized"]), opening)
            for length in (2,3,4):
                if n < length or length in votes or any(
                        opening[:n] == text[j:j+n] for text in rivals for j in range(len(text)-n+1)):
                    continue
                votes[length] = ("early" if e["at_s"] < b["at_s"] else
                                 "pre-cue audio" if e["end_s"] < b["at_s"] else "on time")
        yield {length:votes.get(length,"miss") for length in (2,3,4)}


if __name__ == "__main__":
    data = json.loads((ROOT/"passages.json").read_bytes())["passages"]
    matcher = Matcher(sorted(data,key=lambda x:x["order"]))
    inputs = [(HERE/"timed"/("v3-"+p.name.split(".")[0]+".jsonl"), p) for p in sorted(HERE.glob("*.marks.json"))]
    inputs.append((HERE.parent/"v3/v3-group.jsonl",HERE.parent/"previous-year/group.marks.json"))
    results = [r for log,cues in inputs for r in simulate(matcher,log,cues)]
    print(json.dumps({k:dict(Counter(row[k] for row in results)) for k in (2,3,4)}))
