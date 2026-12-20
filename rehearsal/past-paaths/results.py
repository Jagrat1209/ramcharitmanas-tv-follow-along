"""Combine V2 and V3 timed replays. Do not credit corrections or count a take twice."""
from pathlib import Path
import argparse
import json
import statistics

HERE = Path(__file__).resolve().parent
NEW = [f"z{i}" for i in range(8)] + ["f3","f4","f5"]
OLD = ["first-doha","grandmother","group"]


def readlog(folder, mode, key):
    root = HERE.parent/"v3" if key in OLD else folder
    log = root/(mode+"-"+key+".jsonl")
    events = [json.loads(line) for line in log.read_text("utf8").splitlines()]
    run, summary = events[0],events[-1]
    if (summary["event"] != "report" or run["recording"] != key+".wav" or
            max(e.get("at_s",0) for e in events) > run["duration_s"]+3):
        raise ValueError(f"Incomplete or interrupted run {log}")
    return events


def median(values):
    return round(statistics.median(values),3) if values else None


def combine(logs):
    reports = [log[-1] for log in logs]
    windows = [e for log in logs for e in log if e["event"]=="window"]
    suggestions = [e for log in logs for e in log if e["event"]=="proposal"]
    delays = [e["delay_s"] for e in suggestions if e["correct"]]
    keys = ["transitions","within_2s","late","never_proposed_in_transition","false_advances","manual_only_transitions"]
    result = {k:sum(r[k] for r in reports) for k in keys}
    assert result["transitions"] == len(delays) + result["never_proposed_in_transition"]
    assert result["within_2s"] == sum(t<=2 for t in delays)
    assert len(suggestions) == len(delays)+result["false_advances"]
    result.update(within_500ms=sum(t<=.5 for t in delays),median_s=median(delays),
                  slowest_s=round(max(delays),3) if delays else None,windows=len(windows),
                  analysis_ms=median([w["inference_ms"] for w in windows if not w["quiet"] and
                                      w["end_s"] - w["start_s"] >= .8]),
                  stale=sum(w["stale"] for w in windows),
                  corrections=sum(e["event"]=="simulated_manual_correction" for log in logs for e in log))
    if "early_advances" in reports[0]:
        result.update(progress_windows=sum(w.get("progress") is not None for w in windows),
                      endings=sum(bool(w.get("ending")) for w in windows),
                      early=sum(r["early_advances"] for r in reports))
    return result


def main(folder):
    selections = {"new":NEW,"second":["f8"],"noisy":["group"],"previous":OLD,"all":OLD+NEW+["f8"]}
    output = {}
    for mode in ["v2","v3"]:
        runs = {key:readlog(folder,mode,key) for key in selections["all"]}
        output[mode] = {key:combine([runs[k] for k in keys]) for key,keys in selections.items()}
        output[mode]["clips"] = {k:combine([log]) for k,log in runs.items()}
    print(json.dumps(output, indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",nargs="?",type=Path,default=HERE/"timed")
    main(parser.parse_args().folder)
