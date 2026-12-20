"""Make the two unmodified tuning copies available for isolated browser practice."""
import json, sys
from datetime import datetime,timezone
from bench import HERE, ROOT
sys.path.insert(0,str(ROOT))
from audio_sync import Matcher
from recording_marks import sha256
from rehearsal_lab import Rehearsals,read_json,write_new


def publish(lab,folder):
    wav = folder/"reader.wav"
    marks = read_json(wav.with_suffix(".marks.json"))
    assert sha256(wav)==marks["audio_sha256"] and marks["split"]=="tuning"
    key = lab.add(wav.read_bytes())["key"]
    old = next((x for x in lab.library() if x["key"]==key),None)
    if old:
        stored = read_json(lab.revision(key,old["revision"]))
        if any(stored[k]!=marks[k] for k in ("marks","reader","split","intervals")):
            raise ValueError("Existing marks differ. Keep operator edits.")
        ref = old
    else:
        ref = lab.save(dict(key=key,data=marks))
    for mode,version in (("v2","v2.6.2"),("v3","v3.1"),("duet","v3.1 alternating trial"),
                         ("sensitive","v3.1 sensitive trial"),("safe","v3.2 safe trial"),
                         ("balanced","v3.2 balanced trial"),("aggressive","v3.2 aggressive trial"),
                         ("event","v3.2 balanced with chant checks"),("predictive","v3.2 predictive trial"),
                         ("tune-final","v3.2 Very Aggressive + fallback")):
        src = folder/f"{mode}-clean.jsonl"
        if not src.exists():
            continue
        log = [json.loads(line) for line in src.read_bytes().splitlines()]
        header,summary = log[0], log[-1]
        if summary["event"]!="report":
            continue
        assert header["reader"]==marks["reader"] and header["split"]=="tuning"
        assert summary["transitions"]==len(marks["marks"])-1
        dest = lab.audio_path(key).with_name(ref["revision"]+"-"+sha256(src)[:32]+".jsonl")
        if not dest.exists():
            with dest.open("xb") as f:
                f.write(src.read_bytes())
        assert sha256(dest)==sha256(src)
        report_path = dest.with_suffix(".report.json")
        if not report_path.exists():
            write_new(report_path,dict(version=version,split="tuning",log=dest.name,
                      finished=datetime.fromtimestamp(src.stat().st_mtime,timezone.utc).isoformat(),
                      proposals=[row for row in log if row["event"]=="proposal"],
                      report={k:v for k,v in summary.items() if k!="event"}))
    print(marks["reader"],ref["revision"],len(lab.details(key,ref["revision"])["reports"]))


if __name__=="__main__":
    matcher = Matcher(sorted(read_json(ROOT/"passages.json")["passages"],key=lambda s:s["order"]))
    lab = Rehearsals(ROOT/"rehearsal/takes",matcher,"v3.2")
    for name in ("a","b"):
        publish(lab,HERE/name)

