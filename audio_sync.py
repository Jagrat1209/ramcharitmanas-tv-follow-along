"""Recognizer-independent matching for adjacent चौपाई and दोहा."""

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional


FIRST_ID = "baal-invocation-01"
LAST_ID = "baal-p0042-05"
SYNC_FORMS = frozenset(("चौपाई", "दोहा"))
WINDOW_SECONDS = 4.0
HOP_SECONDS = 0.5
MAX_RESULT_AGE = 2.0
CHAUPAI_END_DELAY = 0.30

PRINTED_PREFIX = re.compile(r"^\s*(?:श्लो|सो|दो|चौ|छं|छन्द|छंद)[०0]\s*[—–-]?\s*")
PRINTED_NUMBER = re.compile(r"[।॥]\s*[०-९0-9]+\s*(?:\([^)]*\))?\s*[।॥]*\s*$")
DEVANAGARI = re.compile(r"[\u0900-\u0903\u0904-\u0939\u093a-\u094f\u0951-\u0963]+")
URDU = re.compile(r"[\u0621-\u063a\u0641-\u064a\u0679-\u06d3]+")
URDU_SPELLING = str.maketrans({"ح": "ہ", "ه": "ہ", "ي": "ی", "ك": "ک"})
SPELLING = str.maketrans({"ँ": "ं", "़": "", "ऽ": "", "\u200c": "", "\u200d": "",
                          "॑": "", "॒": "", "॓": "", "॔": ""})


def words(text):
    return tuple(DEVANAGARI.findall(unicodedata.normalize("NFC", text).translate(SPELLING)))


DOHA_REFRAIN = (
    words("मंगल भवन अमंगल हारी द्रवउ सो दसरथ अजिर बिहारी"),
    words("दीन दयाल बिरिदु संभारी हरहु नाथ मम संकट भारी"),
)
# Whisper sometimes returns the refrain in Urdu script even in Hindi mode.
# Recognize that script here only as evidence to hold, without using it for advances.
URDU_REFRAIN = (
    tuple("منگل بھون امنگل ہاری درو سو دسرتھ اجیر بیہاری".split()),
    tuple("منگل بوان امنگل ہاری تراو سو دسرت اجیر بیہاری".split()),
    tuple("دین دیال برد سمبھاری ہرہو ناتھ مم سنکٹ بھاری".split()),
)


def passage_words(step):
    return words(" ".join(
        PRINTED_NUMBER.sub("", PRINTED_PREFIX.sub("", line))
        for line in step.get("lines") or ()
    ))


def pilot_steps(steps):
    first = next(i for i, step in enumerate(steps) if step["id"] == FIRST_ID)
    last = next((i for i in range(first, len(steps)) if steps[i]["id"] == LAST_ID), None)
    if last is None:
        raise ValueError("The opening range through doha 20 is missing from the passage index.")
    # The opening text remains one scope. Additional scopes use the verified
    # printed lines in the same passage index, even if a gap separates them.
    return steps[first:last + 1] + [s for s in steps[last + 1:] if passage_words(s)]


@lru_cache(maxsize=16384)
def similarity(left, right):
    if left == right:
        return 1.0
    if min(len(left), len(right)) < 3 or abs(len(left) - len(right)) > 1:
        return 0.0
    if len(left) == len(right):
        return 0.8 if sum(a != b for a, b in zip(left, right)) == 1 else 0.0
    shorter, longer = sorted((left, right), key=len)
    difference = next((i for i, char in enumerate(shorter) if char != longer[i]), len(shorter))
    return 0.8 if shorter[difference:] == longer[difference + 1:] else 0.0


def score(heard, verse, opening_only=False):
    width = len(heard)
    starts = len(verse) - width + 1
    return max(
        (sum(similarity(a, b) for a, b in zip(heard, verse[i:i + width])) / width
         for i in range(min(starts, 8) if opening_only else starts)),
        default=0.0,
    )


def refrain_tail(heard, phrases):
    return len(heard) >= 3 and any(score(heard[-3:], line) >= 0.86 for line in phrases)


@dataclass(frozen=True)
class Match:
    from_id: str
    passage_id: str
    score: float
    other_score: float
    words_used: Optional[int]
    cue: str = "next_block"

    @property
    def delay(self):
        return CHAUPAI_END_DELAY if self.cue == "chaupai_end" else 0.0


class Matcher:
    def __init__(self, steps):
        pilot = pilot_steps(steps)
        self.steps = {step["id"]: step for step in pilot}
        self.ids = list(self.steps)
        self.indices = {passage_id: i for i, passage_id in enumerate(self.ids)}
        self.enabled = [step["form"] in SYNC_FORMS for step in pilot]
        self.verses = [passage_words(step) for step in pilot]

    def consecutive(self, previous, following):
        return self.steps[following]["order"] == self.steps[previous]["order"] + 1

    def nearby(self, index):
        order = self.steps[self.ids[index]]["order"]
        return [i for i in range(max(0, index - 2), min(len(self.ids), index + 4))
                if self.steps[self.ids[i]]["order"] - order == i - index]

    def ranges(self):
        ranges = []
        for i, passage_id in enumerate(self.ids):
            s = self.steps[passage_id]
            if not i or not self.consecutive(self.ids[i-1], passage_id) or s["kand"] != ranges[-1]["kand"]:
                ranges.append({"kand": s["kand"], "first_page": s["printed_pages"][0]})
            ranges[-1]["last_page"] = s["printed_pages"][-1]
        return ranges

    def availability(self, passage_id):
        index = self.indices.get(passage_id)
        if index is None:
            return "outside"
        if not self.enabled[index]:
            return "manual_form"
        if index + 1 == len(self.ids) or not self.consecutive(passage_id, self.ids[index + 1]):
            return "end"
        if not self.enabled[index + 1]:
            return "manual_next"
        if not self.verses[index] or not self.verses[index + 1]:
            return "missing_text"
        return "ready"

    def suggest(self, passage_id, transcript):
        return self.assess(passage_id, transcript)[0]

    def ending_match(self, current, heard):
        verse = self.verses[current]
        if self.steps[self.ids[current]]["form"] != "चौपाई" or not heard or heard[-1] != verse[-1]:
            return None
        # A repeated phrase earlier in this block must compete with its ending.
        rivals = [self.verses[i] for i in self.nearby(current) if i != current]
        rivals.append(verse[:-1])
        for width in range(min(5, len(heard), len(verse)), 2, -1):
            phrase = heard[-width:]
            ending = score(phrase, verse[-width:])
            if ending >= 0.92:
                other = max(score(phrase, rival) for rival in rivals)
                if ending - other < 0.18:
                    return None
                return Match(self.ids[current], self.ids[current + 1], ending, other, width, "chaupai_end")
        return None

    def assess(self, passage_id, transcript):
        """Return the proposed next block and whether the latest words match the refrain."""
        if self.availability(passage_id) != "ready":
            return None, False
        current = self.indices[passage_id]
        target = current + 1
        heard = words(transcript)
        refrain = DOHA_REFRAIN if self.steps[passage_id]["form"] == "दोहा" else ()
        if refrain:
            if refrain_tail(heard, refrain):
                return None, True
            urdu = list(URDU.finditer(transcript.translate(URDU_SPELLING)))
            if (urdu and not DEVANAGARI.search(transcript, urdu[-1].end()) and
                    refrain_tail([word.group() for word in urdu], URDU_REFRAIN)):
                return None, True
        min_words = min(3, len(self.verses[target]))
        if min_words < 2:
            return None, False
        peers = [self.verses[i] for i in self.nearby(current)
                 if i != target]
        peers.extend(refrain)
        for width in range(min(len(heard), len(self.verses[target]), 6), min_words - 1, -1):
            phrase = heard[-width:]
            target_score = score(phrase, self.verses[target], opening_only=True)
            if target_score < 0.82:
                continue
            other_score = max(score(phrase, verse) for verse in peers)
            if target_score - other_score >= 0.14:
                return Match(passage_id, self.ids[target], target_score, other_score, width), False
            # A shorter suffix should not override a credible but ambiguous match.
            return None, False
        return self.ending_match(current, heard), False
