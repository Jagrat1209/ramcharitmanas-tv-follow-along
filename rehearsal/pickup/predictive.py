"""Paired policy comparison on the same saved acoustic frames."""
from event_compare import CACHE, CLIPS, EXTRA, run, HERE, sha256, np, json, load


def main():
    data = {}
    for name,path in {**CLIPS,**EXTRA}.items():
        with np.load(CACHE/(name+".npz")) as c:
            assert c["digest"] == sha256(path)
            frames = c["frames"]
            assert np.allclose(c["ends"],[w.end for w in load(path)[2]])
        data[name] = {}
        row = []
        for mode in ("safe","balanced","aggressive"):
            for enabled in (False,True):
                key = mode+("-on" if enabled else "-off")
                result = data[name][key] = run(path,frames,mode,timed_fallback=enabled)
                r = result["report"]
                timers = sum(e.get("cue")=="estimated" for e in result["events"])
                assert enabled or timers==0
                row.append(f'{r["within_2s"]}/{r["transitions"]}f{r["false_advances"]}t{timers}')
        print(name,*row)
    (HERE/"fallback-comparison.json").write_text(json.dumps(data,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
