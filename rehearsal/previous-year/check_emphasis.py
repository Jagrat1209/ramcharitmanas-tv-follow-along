"""Diagnostic replay using causal audio pre-emphasis. This clip has already been inspected."""
import json
from datetime import datetime

import numpy as np

from check_group import HERE, GroupExcerpt, HindiAlignment, replay
from audio_input import AudioWindow


def emphasize(samples, rate=16000):
    """Causal speech emphasis. Reduce the low band that masks consonants."""
    x = np.asarray(samples, dtype=np.float64)
    # 1-pole pre-emphasis with some direct sound for voiced segments
    y = x - 0.95 * np.r_[x[0], x[:-1]]
    # Roll off the highest percussion and codec hiss
    return np.convolve(y, [0.2, 0.6, 0.2], mode="full")[:len(x)]


class Emphasis(HindiAlignment):
    name = "V2.1 with experimental speech emphasis"

    def emissions(self, window):
        if window.channels != 1 or window.rate != 16000:
            raise ValueError("This experiment is for the 16 kHz mono reference.")
        y = emphasize(np.frombuffer(window.pcm, dtype="<i2"))
        gain = min(4, 31000 / max(1, np.abs(y).max()))
        return super().emissions(AudioWindow((gain*y).astype("<i2").tobytes(), 16000, 1, window.end))


if __name__ == "__main__":
    log = HERE / ("emphasis-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".jsonl")
    print(log, flush=True)
    engine = Emphasis()
    result = replay(HERE / "group.wav", HERE / "group.marks.json", log,
                    GroupExcerpt(), engine, "tuning", model=engine.name)
    print(json.dumps(result, indent=2))
