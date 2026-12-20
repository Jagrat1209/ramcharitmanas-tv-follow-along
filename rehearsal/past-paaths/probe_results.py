"""Count opening decisions on paired cue and control windows."""
import json
import sys
from pathlib import Path
from collections import defaultdict

filename = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name("probe.jsonl")
rows = [json.loads(line) for line in filename.read_text("utf8").splitlines()]
groups = defaultdict(list)
pairs = set()
for r in rows:
    group = "solo" if r["clip"] in ("first-doha","grandmother") else "group"
    key = (r["clip"],r["at"],r["mode"],r["offset"])
    if key in pairs:
        raise ValueError("Duplicate window")
    pairs.add(key)
    groups[group,r["mode"],r["offset"]].append(r)
output = {}
for group,n in (("group",18),("solo",11)):
    output[group]={}
    for mode in ("default","context","filtered"):
        before,after = groups[group,mode,-1.4],groups[group,mode,1.4]
        if (len(before)!=n or len(after)!=n or
                {(r["clip"],r["at"]) for r in before} != {(r["clip"],r["at"]) for r in after}):
            raise ValueError(f"Incomplete paired windows for {group} {mode}")
        output[group][mode] = dict(n=n,opening=sum(r["opening"] for r in after),
                                   premature=sum(r["opening"] for r in before),
                                   endings_before=sum(r["ending"] for r in before),
                                   endings_after=sum(r["ending"] for r in after))
print(json.dumps(output,indent=2))
