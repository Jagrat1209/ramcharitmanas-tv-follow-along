"""Aggregate proposal delays. Never count stress copies as new singers."""
from pathlib import Path
from statistics import median
from collections import Counter
import json

HERE = Path(__file__).resolve().parent


def stats(logs):
    events, reports, windows = [], [], []
    for log in logs:
        if not log.exists():
            return
        rows = [json.loads(s) for s in log.read_bytes().splitlines()]
        if rows[-1]["event"]!="report":
            return
        events.extend(e for e in rows if e["event"]=="proposal")
        windows.extend(e for e in rows if e["event"]=="window")
        reports.append(rows[-1])
    delays = [e["delay_s"] for e in events if e["correct"]]
    total = sum(r["transitions"] for r in reports)
    ontime = sum(d<=2 for d in delays)
    assert ontime == sum(r["within_2s"] for r in reports)
    assert total-len(delays) == sum(r["never_proposed_in_transition"] for r in reports)
    inference = [w["inference_ms"] for w in windows if not w["quiet"] and w["end_s"]-w["start_s"] >= .8]
    return dict(on_time=ontime,total=total,late=len(delays)-ontime,missed=total-len(delays),
                false=len(events)-len(delays),early=sum(r.get("early_advances",0) for r in reports) if all("early_advances" in r for r in reports) else None,
                half_second=sum(d<=.5 for d in delays),from_300_to_500_ms=sum(.3<=d<=.5 for d in delays),
                median_s=round(median(delays),3) if delays else None, max_s=round(max(delays),3) if delays else None,
                median_inference_ms=round(median(inference),1) if inference else None,
                cues=Counter(e["cue"] for e in events),
                moves=[dict(block=e["passage_id"],cue=e["cue"],delay_s=round(e["delay_s"],3) if e["correct"] else None,
                            correct=e["correct"],at_s=round(e["at_s"],3)) for e in events])


def main():
    result = {}
    for mode in ("v2-clean","v3-clean","duet-clean","sensitive-clean","v3-light","v3-medium","v3-strong"):
        paths = [HERE/k/(mode+".jsonl") for k in ("a","b")]
        for path in paths:
            result[mode+"-"+path.parent.name] = stats([path])
        result[mode] = stats(paths)
    result["duet-group"] = stats([HERE/"duet-group.jsonl"])
    for key in ("first","second"):
        result[f"muted-{key}"] = stats([HERE/"missing"/f"muted-{key}.jsonl"])
    for k,r in result.items():
        if r:
            print(k,r["on_time"],r["total"],r["late"],r["missed"],r["false"],r["half_second"],
                  r["median_s"],r["max_s"],r["median_inference_ms"],r["cues"])
    (HERE/"results.json").write_text(json.dumps(result,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
