"""Map the tracker's progress through a passage onto the printed image.

The Hindi tracker reports how far into a passage the singers are as a share of
the passage's consonants (see AlignmentStream.track). word-boxes.json records
where each printed word sits in the verse image. Together they give, for each
printed line, a list of (progress, x) points that the TV uses to colour the
sung part of the line.
"""

import json
import time

from alignment import consonants
from audio_sync import PRINTED_NUMBER, PRINTED_PREFIX, words

# Pace limits, in passages per second. A चौपाई takes roughly 6–40 s to sing.
SLOWEST_PACE = 1 / 60
FASTEST_PACE = 1 / 3
PACE_WINDOW = 8.0      # seconds of recent progress used to measure pace
PACE_MIN_SPAN = 1.2    # need at least this much time between samples
HOLD_AFTER = 6.0       # run ahead at most this many seconds of singing past the last located word


def load_boxes(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))["passages"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def build_track(step, rows):
    """Return [{"y": [top, bottom], "marks": [[progress, x], ...]}, ...] or None.

    progress is 0–1 through the passage, x and y are thousandths of the image.
    """
    lines = step.get("lines") or []
    if not rows or len(rows) != len(lines):
        return None
    line_words = [words(PRINTED_NUMBER.sub("", PRINTED_PREFIX.sub("", line))) for line in lines]
    counts = [[len(consonants(word)) for word in group] for group in line_words]
    total = sum(map(sum, counts))
    if not total:
        return None
    track, done = [], 0
    for row, group in zip(rows, counts):
        marks = []
        if "words" in row and len(row["words"]) == len(group):
            for (x0, x1), count in zip(row["words"], group):
                marks += [[done / total, x0], [(done + count) / total, x1]]
                done += count
        elif "span" in row:
            x0, x1 = row["span"]
            marks = [[done / total, x0], [(done + sum(group)) / total, x1]]
            done += sum(group)
        else:
            return None
        track.append({"y": row["y"], "marks": [[round(p, 4), x] for p, x in marks]})
    return track


class ReadingPace:
    """Where the singers are in the current passage and how fast they move.

    Called under the recital lock. Pace carries across passages, since one
    चौपाई takes about as long as the next. Between located points the TV runs
    ahead at this pace, but for at most HOLD_AFTER seconds of singing since the
    last located point. Pauses stop the clock without using up that allowance.
    """

    def __init__(self):
        self.pace = None
        self.revision = 0
        self.clear(None)

    def clear(self, passage_id, now=None):
        self.passage_id = passage_id
        self.fraction = 0.0
        self.at = time.monotonic() if now is None else now
        self.used = 0.0     # seconds already run ahead since the last located point
        self.heard = False
        self.paused = False
        self.samples = []
        self.revision += 1

    def move_to(self, passage_id, now=None):
        if passage_id != self.passage_id:
            self.clear(passage_id, now)

    def ahead(self, now):
        """Seconds of running ahead available at `now`."""
        if self.paused or not self.pace:
            return 0.0
        return min(max(0.0, now - self.at), max(0.0, HOLD_AFTER - self.used))

    def projected(self, now):
        return min(1.0, self.fraction + (self.pace or 0) * self.ahead(now))

    def hear(self, fraction, at):
        """Record progress located by the tracker at audio time `at`."""
        if self.samples and at <= self.samples[-1][0]:
            return False
        fraction = min(1.0, max(0.0, fraction))
        if self.samples and self.samples[-1][1] > fraction + 0.15:
            # Singers went back (a repeated line): measure pace afresh from here.
            self.samples = []
        self.samples = [(t, f) for t, f in self.samples if at - t <= PACE_WINDOW] + [(at, fraction)]
        self.measure()
        self.fraction, self.at, self.used, self.heard, self.paused = fraction, at, 0.0, True, False
        self.revision += 1
        return True

    def pause(self, now=None):
        """Hold the highlight where it is during silence, a refrain or a lost input."""
        if self.paused:
            return
        now = time.monotonic() if now is None else now
        ran = self.ahead(now)
        self.fraction, self.used, self.at, self.paused = self.projected(now), self.used + ran, now, True
        self.revision += 1

    def resume(self, now=None):
        """Singing continues but nothing was located: run on at the learned pace."""
        if not self.paused:
            return
        self.at = time.monotonic() if now is None else now
        self.paused = False
        self.revision += 1

    def measure(self):
        times = [t for t, _ in self.samples]
        if len(self.samples) < 3 or times[-1] - times[0] < PACE_MIN_SPAN:
            return
        mean_t = sum(times) / len(times)
        mean_f = sum(f for _, f in self.samples) / len(self.samples)
        spread = sum((t - mean_t) ** 2 for t in times)
        slope = sum((t - mean_t) * (f - mean_f) for t, f in self.samples) / spread
        if slope <= 0:
            return
        slope = min(FASTEST_PACE, max(SLOWEST_PACE, slope))
        self.pace = slope if self.pace is None else 0.6 * self.pace + 0.4 * slope

    def snapshot(self, now=None):
        now = time.monotonic() if now is None else now
        return {
            "fraction": round(self.fraction, 4),
            "age": round(max(0.0, now - self.at), 3),
            "pace": round(self.pace, 4) if self.pace else None,
            "hold_after": round(max(0.0, HOLD_AFTER - self.used), 3),
            "paused": self.paused,
            "heard": self.heard,
        }
