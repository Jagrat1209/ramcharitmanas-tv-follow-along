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
HOLD_AFTER = 45.0      # run ahead for up to this many seconds of singing past the last located word
DEFAULT_PACE = 1 / 14  # before any pace is learned: a usual चौपाई takes about 14 s
STALE = 0.005          # a located point this close to the previous one is the same word again
CLOSE = 0.04           # a point this far behind the running highlight is ordinary jitter
BACK = 0.15            # a point this far behind is a repeated line, once confirmed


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
    ahead at this pace while singing goes on, so missed words never stop it.
    Pauses stop the clock.

    The tracker keeps reporting the last word it recognised until it finds a
    newer one. Those repeats are ignored, so the highlight is never pulled
    back to a word the singers have already passed. A point well behind the
    highlight counts as a repeated line only when the next point confirms it
    by moving forward from there.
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
        self.behind = None  # (at, fraction) of an unconfirmed jump back
        self.revision += 1

    def move_to(self, passage_id, now=None):
        if passage_id != self.passage_id:
            self.clear(passage_id, now)

    def speed(self):
        return self.pace or DEFAULT_PACE

    def ahead(self, now):
        """Seconds of running ahead available at `now`."""
        if self.paused:
            return 0.0
        return min(max(0.0, now - self.at), max(0.0, HOLD_AFTER - self.used))

    def projected(self, now):
        return min(1.0, self.fraction + self.speed() * self.ahead(now))

    def finished_for(self, now):
        """Seconds of singing since the running highlight reached the end."""
        if self.paused:
            return 0.0
        if self.fraction >= 1.0:
            return max(0.0, now - self.at)
        due = self.at + (1.0 - self.fraction) / self.speed()
        if due - self.at > HOLD_AFTER - self.used:
            return 0.0
        return max(0.0, now - due)

    def anchor(self, fraction, at):
        self.fraction, self.at, self.used, self.heard, self.paused = fraction, at, 0.0, True, False
        self.revision += 1

    def hear(self, fraction, at):
        """Record progress located by the tracker at audio time `at`."""
        if self.samples and at <= self.samples[-1][0]:
            return False
        fraction = min(1.0, max(0.0, fraction))
        if self.samples and abs(fraction - self.samples[-1][1]) <= STALE:
            return False  # the same word again: nothing new, keep running
        shown = self.projected(at)
        if fraction < shown - BACK:
            before, self.behind = self.behind, (at, fraction)
            if not (before and at - before[0] <= 4.0 and before[1] + STALE < fraction < before[1] + BACK):
                return False  # wait for the next point to confirm a repeat
            # Singers went back (a repeated line): measure pace afresh from here.
            self.behind = None
            self.samples = [before, (at, fraction)]
            self.anchor(fraction, at)
            return True
        self.behind = None
        last = self.samples[-1][1] if self.samples else None
        if last is not None and fraction < last:
            return False  # an older word than one already located
        self.samples = [(t, f) for t, f in self.samples if at - t <= PACE_WINDOW] + [(at, fraction)]
        self.measure()
        if fraction >= shown - CLOSE:
            self.anchor(fraction, at)
        else:
            # The highlight ran a little ahead of the singers: hold it where it
            # is until they should have caught up, then go on at the new pace.
            self.fraction, self.used, self.paused = shown, 0.0, False
            self.at = at + (shown - fraction) / self.speed()
            self.heard = True
            self.revision += 1
        return True

    def jump(self, fraction, at):
        """A line boundary was heard (the other singer began): move the
        highlight forward to it, never back."""
        if fraction <= self.projected(at):
            return False
        self.anchor(fraction, at)
        return True

    def pause(self, now=None):
        """Hold the highlight where it is during silence, a refrain or a lost input."""
        if self.paused:
            return
        now = time.monotonic() if now is None else now
        ran = self.ahead(now)
        self.fraction, self.used, self.at, self.paused = self.projected(now), self.used + ran, max(now, self.at), True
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
            "age": round(now - self.at, 3),  # negative while waiting for the singers to catch up
            "pace": round(self.speed(), 4),
            "hold_after": round(max(0.0, HOLD_AFTER - self.used), 3),
            "paused": self.paused,
            "heard": self.heard,
        }


def line_ranges(step):
    """Progress ranges [(start, end), ...] of each printed line of a passage,
    and the word ranges inside each, in the same 0–1 units as the tracker."""
    lines = step.get("lines") or []
    groups = [words(PRINTED_NUMBER.sub("", PRINTED_PREFIX.sub("", line))) for line in lines]
    counts = [[len(consonants(word)) for word in group] for group in groups]
    total = sum(map(sum, counts))
    if not total:
        return [], []
    spans, word_spans, done = [], [], 0
    for group in counts:
        start = done
        for count in group:
            if count:
                word_spans.append((done / total, (done + count) / total))
            done += count
        spans.append((start / total, done / total))
    return spans, word_spans
