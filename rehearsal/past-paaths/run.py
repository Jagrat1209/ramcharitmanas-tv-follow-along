"""Replay private past Paaths from a clean anchor. No app, network or live position."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["v2","v3","paced"])
    parser.add_argument("output", type=Path)
    parser.add_argument("clips", nargs="*")
    args = parser.parse_args()
    code = ROOT/"versions"/"paath-v2" if args.mode == "v2" else ROOT
    sys.path.insert(0, str(code))
    from replay import Matcher, HindiAlignment, replay
    data = (ROOT/"passages.json").read_bytes()
    if data != (code/"passages.json").read_bytes():
        parser.error("Books differ")
    matcher = Matcher(sorted(json.loads(data)["passages"], key=lambda s:s["order"]))
    args.output.mkdir(exist_ok=True, parents=True)
    clips = args.clips or [s.name.split(".")[0] for s in sorted(HERE.glob("*.marks.json"))]
    for clip in clips:
        print(clip, flush=True)
        path = HERE/(clip + ".wav")
        log = args.output/(args.mode+"-"+clip+".jsonl")
        options = {"prediction":"paced"} if args.mode=="paced" else {}
        engine = HindiAlignment(ROOT/"audio-tools"/"indic-hi", **options)
        result = replay(path, path.with_suffix(".marks.json"), log, matcher, engine, "tuning")
        print(json.dumps(result), flush=True)
        del engine


if __name__ == "__main__":
    main()
