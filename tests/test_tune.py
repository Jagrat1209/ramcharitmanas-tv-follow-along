"""Pitch fixtures with empty recognizer output. No real mic or saved position."""
import json
from pathlib import Path
import unittest

try:
    import numpy as np
except ImportError:
    np = None

from alignment import HindiAlignment
from audio_input import AudioWindow, is_quiet
from audio_sync import Matcher
from tune import pitch_frames

ROOT = Path(__file__).resolve().parents[1]
BOOK = Matcher(sorted(json.loads((ROOT/"passages.json").read_bytes())["passages"],key=lambda s:s["order"]))


def phrase(end, transpose=1, flat=False):
    # The last note of the line falls, then there's a breath and a new attack.
    t = np.arange(25600)/16000
    f = np.interp(t,[0,.35,.87,1.08,1.6],[170,170,131,220,265])*transpose
    phase = np.cumsum(2*np.pi*f/16000)
    data = 60*(np.sin(phase)+.32*np.sin(phase*2))*(1+.21*np.sin(13*t))
    data[(t>=.87)&(t<1.08)] = 0
    if flat:
        data = 65*np.sin(2*np.pi*190*t)
    return AudioWindow(data.astype("<i2").tobytes(),16000,1,end)


def stream(mode="very_aggressive",heard=""):
    model = HindiAlignment(prediction=mode,timed_fallback=False)
    model.np = np
    model.emissions = lambda _: np.zeros((79,1))
    model.decode = lambda _: (heard,[],[])
    return model.stream()


def close(s):
    for p in (.61,.75,.92):
        s.timing.add(16*p,p)
    return s


@unittest.skipIf(np is None,"Install the audio dependencies")
class TuneTests(unittest.TestCase):
    def test_quiet_pitch_with_no_words(self):
        w = phrase(16.52)
        for mode in ("safe","balanced","aggressive","very_aggressive"):
            s = close(stream(mode))
            self.assertLess(w.level(),90)
            if s.tune:
                self.assertFalse(is_quiet(s.model,w,w.level()))
            match,hold,heard = s.assess(BOOK,BOOK.ids[2596],w)
            self.assertFalse(hold or heard)
            if mode!="very_aggressive":
                self.assertIsNone(match)
                continue
            self.assertEqual(match.cue,"tune_return")
            self.assertEqual(match.passage_id,BOOK.ids[2597])
            self.assertIsNone(s.assess(BOOK,BOOK.ids[2596],phrase(16.75))[0])

    def test_wordless_pair_needs_a_learned_period_and_two_melodic_endings(self):
        for history in ((),(16,)):
            s = stream()
            s.timing.recent = history
            for n in range(1,32):
                w = phrase(n*.5+.52,flat=n!=16)
                self.assertIsNone(s.assess(BOOK,BOOK.ids[2596],w)[0])
            match = s.assess(BOOK,BOOK.ids[2596],phrase(16.52,1.21))[0]
            if history:
                self.assertEqual(match.cue,"tune_pair")
            else:
                self.assertIsNone(match)

    def test_no_prediction_on_drone_silence_percussion_or_unanchored_tune(self):
        t = np.arange(25600)/16000
        for data in (np.zeros_like(t), 100*np.sin(2*np.pi*150*t),
                     np.random.default_rng(47).normal(size=len(t))*2000*np.exp(-40*(t%.32))):
            w = AudioWindow(data.astype("<i2").tobytes(),16000,1,16.52)
            self.assertIsNone(close(stream()).assess(BOOK,BOOK.ids[2596],w)[0])
        self.assertIsNone(stream().assess(BOOK,BOOK.ids[2596],phrase(16.52))[0])
        self.assertEqual(pitch_frames(np,np.zeros(50),1),[])

    def test_holds_and_boundaries(self):
        for flag in ("paused","repeated"):
            s = close(stream())
            setattr(s.timing,flag,True)
            self.assertIsNone(s.assess(BOOK,BOOK.ids[2596],phrase(16.52))[0])
        for i in (0,2598,2599):
            self.assertIsNone(close(stream()).assess(BOOK,BOOK.ids[i],phrase(16.52))[0])
        for words in ("राम","राम राम राम","जय जय सियाराम","मंगल भवन","सुनहु राम","जिन्ह के श्रवन"):
            self.assertIsNone(close(stream(heard=words)).assess(BOOK,BOOK.ids[2596],phrase(16.52))[0],words)
        self.assertIsNone(close(stream()).assess(BOOK,BOOK.ids[2596],phrase(13))[0])

