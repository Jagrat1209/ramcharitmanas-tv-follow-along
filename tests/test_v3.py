"""Ideal CTC and state synchronization checks. No room audio or live saves."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from alignment import CONSONANTS, HOLDS, HindiAlignment, consonants, reduce_backing
from audio_input import AudioWindow, continuing_voice, is_quiet, publication_wait
from audio_sync import Match, Matcher
from paath import ROOT, Recital

try:
    import numpy as np
except ImportError:
    np = None

STEPS = sorted(json.loads((ROOT/"passages.json").read_text("utf8"))["passages"], key=lambda s:s["order"])
BOOK = Matcher(STEPS)


class DisplayTests(unittest.TestCase):
    def test_early_cue_uses_only_fresh_continuing_input(self):
        match = Match("a", "b", 5, 1, None, "paced_end")
        self.assertAlmostEqual(publication_wait(match,.56),.3)
        self.assertEqual(publication_wait(match,.92),0)
        old = AudioWindow(b"\x00\x04"*16000,16000,1,10)
        self.assertFalse(continuing_voice(old,AudioWindow(bytes(9600),16000,1,10.86)))
        self.assertFalse(continuing_voice(old,AudioWindow(old.pcm,16000,1,10.2)))
        self.assertFalse(continuing_voice(old,AudioWindow(old.pcm[:800],16000,1,10.86)))
        self.assertTrue(continuing_voice(old,AudioWindow(old.pcm[-9600:],16000,1,10.86)))

    def test_publish_after_atomic_save_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"isolated.json"
            r = Recital(path, rehearsal=True)
            start = r.read(tv=True)
            cursor = start["cursor"]
            with patch.object(r, "save", side_effect=OSError("full")):
                with self.assertRaises(OSError):
                    r.update({"action":"next"})
            self.assertEqual(r.read()["cursor"], cursor)
            result = []
            writer = threading.Thread(target=lambda: result.append(r.read(tv=True, after=cursor)))
            writer.start()
            r.update({"action":"next"})
            writer.join(2)
            self.assertEqual(result[0]["current"], start["next"])
            self.assertNotEqual(result[0]["cursor"], cursor)
            again = Recital(path)
            self.assertEqual(again.read(tv=True, after=result[0]["cursor"])["current"], start["next"])
            self.assertFalse(again.suggest.active)

    def test_inherit_v2_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory/"passages.json").write_bytes((ROOT/"passages.json").read_bytes())
            old = directory/"position-v2.6.2.json"
            original = json.dumps({"step_id":BOOK.ids[45],"passage_id":BOOK.ids[45]})
            old.write_text(original)
            with patch("paath.ROOT", directory), patch("paath.DEFAULT_STATE", directory/"v3.json"):
                r = Recital(None)
                self.assertEqual(r.read()["current"]["id"], BOOK.ids[45])
                r.update({"action":"next"})
                self.assertEqual(Recital(None).read()["current"]["id"], BOOK.ids[46])
            self.assertEqual(old.read_text(), original)


@unittest.skipIf(np is None, "optional NumPy missing")
class ContinuousTests(unittest.TestCase):
    def setUp(self):
        self.model = HindiAlignment()
        self.model.np = np
        self.model.projection = np.vstack((np.zeros((4,len(CONSONANTS))), np.eye(len(CONSONANTS))))
        self.model.tokens = {i+4: chars[0] for i, chars in enumerate(CONSONANTS)}
        self.stream = self.model.stream()

    def feed(self, index, text, at):
        groups = consonants(text)
        ids = [i for c in groups for i in (0, c+4)]
        ids = [0]*max(0, 79-len(ids)) + ids
        self.model.emissions = lambda _: np.eye(len(CONSONANTS)+4)[ids]*20
        return self.stream.assess(BOOK, BOOK.ids[index], AudioWindow(bytes(51200),16000,1,at))

    def test_guarded_end_and_repeat(self):
        text = "".join(BOOK.verses[14])
        self.assertIsNone(self.feed(14,text[-23:],2)[0])
        self.assertTrue(self.stream.ending)
        self.assertEqual(self.stream.progress,100)
        self.assertIsNone(self.feed(14,text[:18],2.6)[0])
        self.assertLess(self.stream.progress,70)
        self.assertIsNotNone(self.feed(14,"".join(BOOK.verses[15])[:26],3.2)[0])
        self.feed(15,"राम राम",4)
        self.assertIsNone(self.stream.progress)
        self.assertIsNone(self.stream.armed_at)

    def test_trial_needs_multiple_locations_and_never_predicts_a_doha(self):
        self.model.prediction = "paced"
        text = "".join(BOOK.verses[14])
        self.assertIsNone(self.feed(14,text[-23:],2)[0])
        self.stream.clear()
        self.stream.approach = [(1.0,82), (1.4,95)]
        self.assertEqual(self.feed(14,text[-23:],2)[0].cue,"paced_end")
        self.stream.clear()
        self.stream.approach = [(1.0,82), (1.4,95)]
        self.assertIsNone(self.feed(17,"".join(BOOK.verses[17])[-24:],2)[0])
        self.assertIsNone(self.feed(17,"मंगल भवन अमंगल हारी",2.6)[0])

    def test_alternating_needs_both_end_alignment_and_a_plausible_deadline(self):
        self.model.prediction = "alternating"
        for index, deadline, expected in [(14,2.4,True),(14,7,False),(17,2.4,False)]:
            self.stream.clear()
            self.stream.approach = [(1,82),(1.4,95)]
            self.stream.timing.due = deadline
            match = self.feed(index,"".join(BOOK.verses[index])[-23:],2)[0]
            if expected:
                self.assertEqual(match.cue,"timed_end")
                self.assertAlmostEqual(publication_wait(match,.55),.5)
            else:
                self.assertIsNone(match)

    def test_alternating_holds_during_refrains_repeats_and_manual_forms(self):
        self.model.prediction = "alternating"
        for index in (14,17,18,2596,2610):
            for text in (*HOLDS,"हनुमत डटे रहो आसन पर जब तक कथा राम की हो",
                         "".join(BOOK.verses[index])[:25],"राम राम राम"):
                self.stream.clear()
                self.stream.timing.due = 2
                self.assertIsNone(self.feed(index,text,2)[0],text)
        self.assertIsNone(self.feed(0,"".join(BOOK.verses[1]),2)[0])

    def test_phonetic_variation_and_extra_ram(self):
        for i in (14,15,19,20,22,23):
            following = "".join(BOOK.verses[i+1])[:28]
            variant = following.translate(str.maketrans("वबशषण", "बवससन"))
            self.assertEqual(self.feed(i, "राम राम " + variant, 2)[0].passage_id,BOOK.ids[i+1])
        for text in ("राम राम राम राम", "जय जय सियाराम", "सियावर रामचंद्र की जय"):
            self.assertIsNone(self.feed(18, text, 2)[0])

    def test_refrain_chants_ram_and_manual_forms(self):
        for index in (17,18):
            for chant in HOLDS:
                self.assertIsNone(self.feed(index,chant,2)[0],chant)
        self.assertIsNone(self.feed(0,"".join(BOOK.verses[1]),4)[0])
        self.assertIsNone(self.stream.previous)

    def test_faint_modulation_not_constant_hum(self):
        x = np.full(6400,32,dtype="<i2")
        def quiet():
            w = AudioWindow(x.tobytes(),16000,1,2)
            return is_quiet(self.model,w,w.level())
        self.assertTrue(quiet())
        x[::5] = 12
        x[3200:] = 86
        self.assertFalse(quiet())
        result = reduce_backing(np,np.tile(x,4).astype("float32"))
        self.assertEqual(len(result),4*len(x))
        self.assertTrue(np.isfinite(result).all())

    def test_all_seven_kands(self):
        # Sample different printed pages, variable block lengths, and late dohas.
        eligible = [i for i, key in enumerate(BOOK.ids) if BOOK.availability(key)=="ready"]
        self.assertEqual(len(eligible),5692)
        kands = set()
        for i in eligible[::53]:
            kands.add(STEPS[i]["kand"])
            self.assertIsNone(self.feed(i,"".join(BOOK.verses[i]),2)[0], BOOK.ids[i])
            result = self.feed(i,"राम " + "".join(BOOK.verses[i+1]),3)[0]
            self.assertIsNotNone(result, BOOK.ids[i])
            self.assertEqual(result.passage_id, BOOK.ids[i+1])
        self.assertEqual(len(kands),7)
