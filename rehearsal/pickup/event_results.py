"""Compact, transcript-free summary of completed local tuning passes."""
import json
from statistics import median
from bench import HERE


def summary(mode):
    reports = []
    inferences = []
    proposals = []
    for take in ('a','b'):
        rows = [json.loads(l) for l in (HERE/take/(mode+'-clean.jsonl')).read_bytes().splitlines()]
        report = rows[-1]
        assert report["event"]=="report"
        reports.append(report)
        proposals += [dict(take=take,at_s=round(r["at_s"],3),correct=r["correct"],cue=r.get("cue"),
                           delay_s=round(r["delay_s"],4) if r.get("delay_s") is not None else None)
                      for r in rows if r["event"]=="proposal"]
        inferences.extend(r["inference_ms"] for r in rows if r["event"]=="window"
                          and not r["quiet"] and r["inference_ms"]>=1)
    delays = [e["delay_s"] for e in proposals if e["correct"]]
    result = {k:sum(r[k] for r in reports) for k in ("transitions","within_2s","late",
              "never_proposed_in_transition","false_advances")}
    result.update(a=reports[0]["within_2s"],b=reports[1]["within_2s"],
                  median_s=round(median(delays),3),max_s=max(delays),
                  half_second=sum(d<=.5 for d in delays),
                  goal_band=sum(.3<=d<=.5 for d in delays),
                  median_analysis_ms=round(median(inferences),1),proposals=proposals)
    return result


if __name__=="__main__":
    data = {name:summary(name) for name in ("v2","v3","safe","balanced","aggressive","event")}
    for k,r in data.items():
        print(k,*[v for sub,v in r.items() if sub!="proposals"])
    data["balanced-group"]=json.loads((HERE/"balanced-group.jsonl").read_bytes().splitlines()[-1])
    (HERE/"event-results.json").write_text(json.dumps(data,indent=2),encoding="utf8")
