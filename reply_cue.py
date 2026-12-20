"""Experimental cue for this Paath's alternating singers, using the USB track.

The second singer is close to the microphone. Require a complete quiet/loud
cycle and a recent operator-calibrated pace, never advance on a timer alone.
"""
from statistics import median
from collections import deque

from audio_sync import Match


def eligible(here, following):
    return (here and following and here["kand"] == following["kand"]
            and here["form"] == following["form"] == "चौपाई"
            and len(here["lines"]) == len(following["lines"]) == 2
            and following["order"] == here["order"] + 1)


def replies(levels):
    """Yield completed close-mic responses, using 100 ms RMS samples."""
    import numpy as np
    high = np.flatnonzero(levels >= 3400)
    for run in np.split(high, np.flatnonzero(np.diff(high) > 9) + 1):
        if len(run) < 48:
            continue
        start, end = int(run[0]), int(run[-1]) + 1
        if not 68 <= end-start <= 120 or len(run) < .65*(end-start):
            continue
        if start < 50 or end+10 > len(levels):
            continue
        before, during, after = levels[start-50:start], levels[start:end], levels[end:end+10]
        loud = np.median(during)
        if (loud < 4500 or np.median(before) > loud*.16 or max(after[3:]) > loud*.42
                or np.median(after) > loud*.12 or np.std(during) < loud*.15
                or np.count_nonzero(before > 40) < 3):
            continue
        yield start/10, end/10


def predict(turns, marks, matcher, now):
    """Marks are (time, passage id) in display order. Use only past marks."""
    if not turns or not marks:
        return None
    start, end = turns[-1]
    at, key = marks[-1]
    if not 1 <= now-end <= 1.85 or not 4 <= start-at <= 12.5:
        return None
    if matcher.availability(key) != "ready":
        return None
    book = matcher.steps
    step = book[key]
    following = book[matcher.ids[matcher.indices[key]+1]]
    if not eligible(step, following):
        return None
    # Learn from earlier on-screen changes that agreed with actual responses.
    anchors = []
    for (t, previous), (u, target) in zip(marks, marks[1:]):
        if u < now-360:
            continue
        if previous not in book or target not in book:
            anchors.clear()
            continue
        a, b = book[previous], book[target]
        if b["order"] != a["order"]+1 or b["kand"] != a["kand"]:
            anchors.clear()
        elif (a["form"] == "चौपाई" and len(a["lines"]) == 2
              and 14 <= u-t <= 23 and any(abs(u-finish) <= 1.6 for _,finish in turns[:-1])):
            anchors.append(u-t)
    if len(anchors) < 2:
        return None
    period = median(anchors[-5:])
    if not .83*period <= end-at <= 1.17*period:
        return None
    if not .36*period <= end-start <= .62*period:
        return None
    if not any(.84*period <= end-last <= 1.16*period for _,last in turns[:-1]):
        return None
    return dict(passage_id=key, target=following["id"], end=end, period=period)


class ReplyTracker:
    """Retain only levels and local position timestamps. Never operate Auto."""
    def __init__(self):
        self.levels = deque(maxlen=4000)
        self.marks = deque(maxlen=64)
        self.last = None
        self.sent = None

    def observe(self, window, since, key, matcher):
        import numpy as np
        if self.last is None or self.last < window.start-.05 or self.last > window.end:
            self.levels.clear()
            self.marks.clear()
            self.last = window.start
        if not self.marks or self.marks[-1] != (since,key):
            if self.marks and self.marks[-1][1] == key:
                self.marks.clear()
            self.marks.append((since,key))
        count = int((window.end-self.last)*10)
        if count <= 0:
            return None
        width = round(window.rate/10)*window.channels
        x = np.frombuffer(window.pcm, "<i2")
        offset = max(0,round((self.last-window.start)*window.rate)*window.channels)
        count = min(count,(len(x)-offset)//width)
        if count <= 0:
            return None
        blocks = x[offset:offset+count*width].astype("float32").reshape(count,width)
        self.levels.extend(np.sqrt(np.mean(blocks**2,axis=1)))
        self.last += count/10
        if self.sent == since or self.last-since < 14 or len(self.marks) < 3:
            return None
        base = self.last-len(self.levels)/10
        turns = list(replies(np.asarray(self.levels)))
        marks = [(t-base,k) for t,k in self.marks]
        decision = predict(turns,marks,matcher,window.end-base)
        if decision:
            self.sent = since
            return Match(key,decision["target"],0,0,None,"reply_estimate")
