"""Add only reviewed local V3 runs to the private Rehearsals shelf, once."""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from audio_sync import Matcher
from paath import APP_VERSION
from rehearsal_lab import Rehearsals, read_json, write_new
from recording_marks import sha256


def import_run(lab, filename, digest):
    if sha256(filename) != digest:
        raise ValueError(f"Marks changed since the timed run: {filename}")
    data = read_json(filename)
    audio = filename.with_name(filename.name.replace(".marks.json", ".wav"))
    if data["audio_sha256"] != sha256(audio) or data["split"] != "tuning":
        raise ValueError("Use the original tuning take")
    log = HERE/"timed"/("v3-" + audio.stem + ".jsonl")
    events = [json.loads(line) for line in log.read_text("utf8").splitlines()]
    header, summary = events[0], events[-1]
    if (header["recording"] != audio.name or header["marks"] != filename.name or
            header["recognizer"] != "IndicWav2Vec Hindi CTC · V3" or header["reader"] != data["reader"]
            or summary["event"] != "report" or max(e.get("at_s",0) for e in events) > header["duration_s"] + 3
            or summary["transitions"]+summary["manual_only_transitions"] != len(data["marks"])-1):
        raise ValueError(f"Interrupted or mismatched log: {log}")
    key = lab.add(audio.read_bytes())["key"]
    prior = [t for t in lab.library() if t["key"] == key]
    if prior:
        # Never shadow a correction made through the UI.
        ref = prior[0]
        saved = read_json(lab.revision(key, ref["revision"]))
        if any(saved[f] != data[f] for f in ("reader","split","marks","intervals")):
            raise ValueError(f"Existing marks differ for {audio.name}")
    else:
        ref = lab.save(dict(key=key, data=data))
    stem = ref["revision"] + "-" + sha256(log)[:32]
    dest = lab.audio_path(key).with_name(stem + ".jsonl")
    if not dest.exists():
        with dest.open("xb") as out:
            out.write(log.read_bytes())
    if sha256(log) != sha256(dest):
        raise ValueError("Log conflict")
    file = dest.with_suffix(".report.json")
    report = {k:v for k,v in summary.items() if k!="event"}
    if not file.exists():
        write_new(file, dict(report=report, proposals=[e for e in events if e["event"]=="proposal"],
                             version=APP_VERSION, split="tuning", log=dest.name,
                             finished=datetime.fromtimestamp(log.stat().st_mtime, timezone.utc).isoformat()))
    details = lab.details(key, ref["revision"])
    if not any(r["report"]==report and r["log"]==dest.name for r in details["reports"]):
        raise ValueError("Saved result mismatch")
    print(audio.stem, data["reader"], report["transitions"])


def main():
    if APP_VERSION != "v3.0":
        raise ValueError("These are V3.0 runs")
    book = read_json(ROOT/"passages.json")["passages"]
    lab = Rehearsals(ROOT/"rehearsal"/"takes", Matcher(sorted(book,key=lambda s:s["order"])), APP_VERSION)
    for name,digest in read_json(HERE/"cues-sha256.json").items():
        import_run(lab, HERE/name, digest)
    print(lab.comparison()["groups"]["tuning"])


if __name__ == "__main__":
    main()
