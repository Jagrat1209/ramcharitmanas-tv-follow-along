"""Full-book synthetic phone probe with no microphone, cues or live position."""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from alignment import CONSONANTS, HindiAlignment, consonants
from audio_input import AudioWindow
from audio_sync import Matcher


def main():
    source = Path(__file__).resolve().parents[1]/"passages.json"
    book = Matcher(sorted(json.loads(source.read_text("utf8"))["passages"], key=lambda s:s["order"]))
    model = HindiAlignment()
    model.np = np
    model.projection = np.vstack((np.zeros((4,len(CONSONANTS))),np.eye(len(CONSONANTS))))
    model.tokens = {i+4: chars[0] for i, chars in enumerate(CONSONANTS)}
    identity = np.eye(4+len(CONSONANTS))*20
    dummy = AudioWindow(bytes(51200),16000,1,1.6)

    def run(key, text):
        ids = [id for c in consonants(text) for id in (0, c+4)]
        model.emissions = lambda _: identity[ids]
        return model.stream().assess(book, key, dummy)[0]

    counts = {}
    missed, false = [], []
    for i, key in enumerate(book.ids):
        if book.availability(key)!="ready":
            continue
        stats = counts.setdefault(book.steps[key]["kand"], Counter())
        stats["eligible"] += 1
        # Printed grapheme lengths vary, take a fixed number of code points.
        opening = "".join(book.verses[i+1])[:24]
        variant = opening.translate(str.maketrans("वबशषण", "बवससन"))
        proposal = run(key,"राम " + variant)
        if proposal and proposal.passage_id==book.ids[i+1]:
            stats["opening"] += 1
        else:
            missed.append(key)
        repeated = "".join(book.verses[i])[:24]
        if run(key,repeated):
            stats["false"] += 1
            false.append(key)
    print(json.dumps(dict(by_kand=counts, totals=sum(counts.values(),Counter()),
                          no_opening=missed, repeated_opening_false=false),ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
