"""Paced replay on the three original marked recordings, with no recital state."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("v2", "v3", "paced"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    code = ROOT / "versions" / "paath-v2" if args.engine == "v2" else ROOT
    if not (code/"replay.py").is_file():
        parser.error("Extract paath-v2.6.2.zip into versions first.")
    sys.path.insert(0, str(code))
    from replay import replay, HindiAlignment, Matcher
    source = (ROOT/"passages.json").read_bytes()
    if (code/"passages.json").read_bytes() != source:
        parser.error("The book differs between versions.")
    matcher = Matcher(sorted(json.loads(source)["passages"], key=lambda s:s["order"]))
    args.output.mkdir(exist_ok=True, parents=True)
    for clip in ("previous-year/group","reader-a/first-doha","reader-b/grandmother"):
        base = ROOT/"rehearsal"/clip
        log = args.output/(args.engine+"-"+base.name+".jsonl")
        print(clip, flush=True)
        options = {"prediction":"paced"} if args.engine=="paced" else {}
        engine = HindiAlignment(ROOT/"audio-tools"/"indic-hi", **options)
        result = replay(base.with_suffix(".wav"), base.with_suffix(".marks.json"), log,
                        matcher, engine, "tuning" if clip.startswith("reader-a") else "evaluation")
        print(json.dumps(result),flush=True)
        del engine


if __name__ == "__main__":
    main()
