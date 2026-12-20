"""Event tracking checks. No real input, saved Paath position or live HTTP server."""
import io
import json
from pathlib import Path
from unittest.mock import patch
import tempfile
import threading
import time
import unittest

from alignment import (EVENT_MODES, HindiAlignment, SUNG_HOLDS, consonants, CONSONANTS,
                       sung_syllables, supports_short_cue)
from audio_input import AudioWindow, break_audio, carry_rhythm, new_stream
from audio_sync import Match, Matcher
from paath import ROOT, Recital
try:
    import numpy as np
except ImportError:
    np = None

BOOK = Matcher(sorted(json.loads((ROOT/"passages.json").read_bytes())["passages"],key=lambda s:s["order"]))


def peaks(text):
    return [[int(g==x) for g in range(len(CONSONANTS))] for x in consonants(text)]


class Timing(unittest.TestCase):
    def test_history_needs_anchors_and_clears_on_repeat_and_long_pause(self):
        model = HindiAlignment(prediction="balanced")
        stream = model.stream()
        for p in (.15,.25,.36,.48):
            stream.timing.add(16*p,p)
        history = carry_rhythm(stream,BOOK,BOOK.ids[2596],BOOK.ids[2597])
        self.assertAlmostEqual(history[0],16)
        self.assertFalse(carry_rhythm(stream,BOOK,BOOK.ids[2596],BOOK.ids[2598]))
        self.assertFalse(carry_rhythm(stream,BOOK,BOOK.ids[17],BOOK.ids[18]))
        stream = new_stream(model,history)
        self.assertIsNone(stream.timing.due)
        stream.timing.add(18,.125)
        stream.timing.add(19,.1875)
        self.assertAlmostEqual(stream.timing.due,32)
        self.assertTrue(break_audio(stream,20))
        self.assertTrue(stream.timing.near(32))
        for t in range(41,68):
            break_audio(stream,t/2)
        self.assertIsNone(stream.timing.due)
        self.assertFalse(stream.timing.recent)
        for p in (.15,.25,.36,.48):
            stream.timing.add(40+16*p,p)
        stream.timing.add(50,.1)
        self.assertIsNone(stream.timing.due)
        self.assertFalse(stream.timing.learned())

    def test_adaptation(self):
        for mode in EVENT_MODES:
            s = HindiAlignment(prediction=mode).stream()
            s.progress_at = 4
            limits = []
            for p in (0,52,77,97):
                s.progress = p
                limits.append(s.limits(BOOK,14,5)[1])
            self.assertEqual(limits,sorted(limits,reverse=True))
            self.assertEqual(limits[0]==limits[-1],mode=="safe")
            s.input_quality = .1
            self.assertEqual(s.limits(BOOK,14,5),s.model.thresholds)
            s.input_quality = 1
            s.progress_at = None
            s.timing.due = 5
            s.limits(BOOK,18,5)
            self.assertNotIn(s.stage,("near return","overdue"))

    def test_syllable_guard(self):
        for i in (14,17,18,2596,2611):
            for text in (*SUNG_HOLDS,"राम राम","".join(BOOK.verses[i])):
                self.assertIsNone(sung_syllables(BOOK,i,text))
        self.assertIsNotNone(sung_syllables(BOOK,2611,"दाती पाती दी"))

    def test_short_opening_rejects_chant_collisions(self):
        short = Match("a","b",3,0,None,"timed_return")
        self.assertFalse(supports_short_cue(short,"दीवया","दिब्यबसनभूषन"))
        self.assertFalse(supports_short_cue(short,"डर थे","दूरितेताहि"))
        self.assertTrue(supports_short_cue(short,"जाति पा","जातिपाँतिधनु"))
        weak = Match("a","b",3.2,1.5,None,"next_block")
        self.assertFalse(supports_short_cue(weak,"दीन ही आखर भगवान","भगतहेतुभगवानप्रभुर"))
        self.assertTrue(supports_short_cue(weak,"त्योरे ही सहरहे तेस","निदरहिंसरितसिंधु"))

    def test_two_advancing_locations_required_for_recovery(self):
        for ahead in (2,3):
            s = HindiAlignment(prediction="balanced").stream()
            line = "".join(BOOK.verses[2596+ahead])
            s.look_ahead(BOOK,2596,peaks(line)[:9],1)
            self.assertIsNone(s.recovery)
            s.look_ahead(BOOK,2596,peaks(line)[:9],1.6)
            self.assertIsNone(s.recovery)
            s.look_ahead(BOOK,2596,peaks(line)[:14],2.2)
            self.assertEqual(s.recovery,(BOOK.ids[2596+ahead],2.2))
            s.break_audio()
            self.assertIsNone(s.recovery)


@unittest.skipIf(np is None,"Requires optional audio installation")
class IdealEvidence(unittest.TestCase):
    def test_modes_across_book(self):
        model = HindiAlignment()
        model.np = np
        model.projection = np.vstack((np.zeros((4,len(CONSONANTS))),np.eye(len(CONSONANTS))))
        model.tokens = {i+4:chars[0] for i,chars in enumerate(CONSONANTS)}

        def feed(stream,index,text,at):
            ids = [i for c in consonants(text) for i in (0,c+4)]
            model.emissions = lambda _: np.eye(len(CONSONANTS)+4)[[0]*max(0,79-len(ids))+ids]*20
            return stream.assess(BOOK,BOOK.ids[index],AudioWindow(bytes(51200),16000,1,at))[0]

        ready = [i for i,key in enumerate(BOOK.ids) if BOOK.availability(key)=="ready"]
        sample = ready[::53]
        self.assertEqual(len({BOOK.steps[BOOK.ids[i]]["kand"] for i in sample}),7)
        for mode in EVENT_MODES:
            model.prediction = mode
            for i in sample:
                s = model.stream()
                text = "".join(BOOK.verses[i])
                self.assertIsNone(feed(s,i,text,2),BOOK.ids[i])
                self.assertIsNone(feed(s,i,text,2.6),BOOK.ids[i])
                following = "".join(BOOK.verses[i+1]).translate(str.maketrans("वबशषण","बवससन"))
                match = feed(s,i,"राम राम "+following,3.2)
                self.assertIsNotNone(match,(mode,BOOK.ids[i]))
                self.assertEqual(match.passage_id,BOOK.ids[i+1])
            for i in (14,17,18,2596,2610):
                for text in (*SUNG_HOLDS,"राम राम"):
                    s = model.stream()
                    s.timing.due = 2
                    self.assertIsNone(feed(s,i,text,2),(mode,i,text))
            self.assertIsNone(feed(model.stream(),0,"".join(BOOK.verses[1]),2))


class Controls(unittest.TestCase):
    def setUp(self):
        path = tempfile.TemporaryDirectory()
        self.addCleanup(path.cleanup)
        self.recital = Recital(Path(path.name)/"fixture.json")
        self.recital.update(dict(action="jump",step_id=BOOK.ids[2596]))
        self.s = self.recital.suggest
        self.s.active = self.s.auto = True
        self.s.recognizer.session = object()

    def send(self,action,**fields):
        return self.recital.update_suggest(dict(action=action,revision=self.s.revision,
                                                instance=self.s.instance,**fields),phone=True)

    def test_v31_migration_is_isolated(self):
        root = self.recital.state_file.parent
        (root/"passages.json").write_bytes((ROOT/"passages.json").read_bytes())
        previous = root/"position-v3.1.json"
        older = root/"position-v3.0.json"
        previous.write_text(json.dumps(dict(step_id=BOOK.ids[2596])))
        older.write_text(json.dumps(dict(step_id=BOOK.ids[14])))
        before = previous.read_bytes()
        with patch("paath.ROOT",root),patch("paath.DEFAULT_STATE",root/"position-v3.2.json"):
            r = Recital(None)
            self.assertEqual(r.suggest.passage_id,BOOK.ids[2596])
            r.update(dict(action="next"))
            self.assertEqual(Recital(None).suggest.passage_id,BOOK.ids[2597])
            self.assertEqual(previous.read_bytes(),before)

    def test_revision_cancels_pending_move(self):
        s = self.s
        old = s.revision
        session = s.recognizer.session
        self.send("mode",engine="balanced")
        self.assertIs(session,s.recognizer.session)
        self.assertEqual(s.profile,"balanced")
        self.assertEqual(self.recital.engines["alignment"].prediction,"guarded")
        w = AudioWindow(bytes(32000),16000,1,time.monotonic())
        s.finish(threading.Event(),old,w,500,Match(s.passage_id,BOOK.ids[2597],5,1,None),
                 0,io.StringIO(),"test",w.end,"listening")
        self.assertEqual(s.passage_id,BOOK.ids[2596])
        self.send("switch",auto=False)
        self.assertFalse(s.auto)
        for action in ("practice","practice-auto","cancel"):
            with self.assertRaises(ValueError):
                self.send(action)
        with self.assertRaises(ValueError):
            self.recital.update_suggest(dict(action="switch",auto=True,revision=old,instance=s.instance))
        self.send("stop")
        self.assertFalse(s.active)

    def test_stale_wrong_and_confirmed_recovery(self):
        s = self.s
        target = BOOK.ids[2598]
        s.recovery = (target,time.monotonic()-4)
        with self.assertRaises(ValueError):
            self.send("accept",target=target)
        s.recovery = (target,time.monotonic())
        with self.assertRaises(ValueError):
            self.send("accept",target=BOOK.ids[2597])
        self.assertEqual(s.passage_id,BOOK.ids[2596])
        self.send("accept",target=target)
        self.assertEqual(s.passage_id,target)
        self.assertIsNone(s.recovery)
        self.assertEqual(Recital(self.recital.state_file).read()["current"]["id"],target)
        s.recent = (14,15)
        self.recital.update(dict(action="previous"))
        self.assertFalse(s.recent)

    def test_short_suggestion_remains_tappable_and_clears_on_hold(self):
        self.send("mode",engine="balanced")
        self.send("switch",auto=False)
        s = self.s
        w = AudioWindow(bytes(32000),16000,1,time.monotonic())
        def publish(match,status):
            s.finish(threading.Event(),s.revision,w,500,match,.2,io.StringIO(),"test",w.end,status)
        publish(Match(s.passage_id,BOOK.ids[2597],5,1,None),"listening")
        publish(None,"listening")
        self.assertTrue(s.snapshot()["proposal"])
        publish(None,"refrain")
        self.assertIsNone(s.snapshot()["proposal"])

    def test_auto_carries_rhythm_once_and_manual_clears(self):
        self.send("mode",engine="balanced")
        s = self.s
        stream = s.recognizer.stream()
        for p in (.1,.25,.4,.6):
            stream.timing.add(p*16,p)
        w = AudioWindow(bytes(32000),16000,1,time.monotonic())
        s.finish(threading.Event(),s.revision,w,500,Match(s.passage_id,BOOK.ids[2597],5,1,None),
                 0,io.StringIO(),"test",w.end,"listening",tracking=stream)
        self.assertEqual(s.passage_id,BOOK.ids[2597])
        self.assertAlmostEqual(s.recent[0],16)
        self.recital.update(dict(action="previous"))
        self.assertFalse(s.recent)

