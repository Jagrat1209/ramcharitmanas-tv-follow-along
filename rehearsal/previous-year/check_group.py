"""Standalone replay of the page 1027 group clip. Never loads or saves an operator position."""
import json
import sys
from pathlib import Path
from datetime import datetime

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from alignment import HindiAlignment
from audio_sync import Matcher, SYNC_FORMS, passage_words
from replay import replay


class GroupExcerpt(Matcher):
    """Provide book text for the local neighbourhood only, without changing the pilot."""
    def __init__(self):
        lines = json.loads((HERE / "page-1027.json").read_text(encoding="utf-8"))
        book = json.loads((ROOT / "passages.json").read_text(encoding="utf-8"))
        by_order = sorted(book["passages"], key=lambda s: s["order"])
        first = next(i for i, s in enumerate(by_order) if s["id"] == next(iter(lines)))
        excerpt = by_order[first:first + len(lines)]
        if [s["id"] for s in excerpt] != list(lines):
            raise ValueError("Edition does not match the local reference.")
        self.steps = {s["id"]: dict(s, lines=lines[s["id"]]) for s in excerpt}
        self.ids = list(self.steps)
        self.indices = {key: i for i, key in enumerate(self.ids)}
        self.enabled = [s["form"] in SYNC_FORMS for s in excerpt]
        self.verses = [passage_words(s) for s in self.steps.values()]


if __name__ == "__main__":
    log = HERE / ("group-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".jsonl")
    print(log, flush=True)
    result = replay(HERE / "group.wav", HERE / "group.marks.json", log,
                    GroupExcerpt(), HindiAlignment(), "evaluation", model="Hindi alignment V2.1, page 1027 local text")
    print(json.dumps(result, indent=2))
