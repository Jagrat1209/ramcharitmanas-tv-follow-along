"""Timer and TV signal tests with a disposable local position and no audio hardware."""
import io
import tempfile
import threading
import time
import unittest
from pathlib import Path

from alignment import ESTIMATE_GRACE, TurnTiming
from audio_input import AudioWindow, break_audio, carry_rhythm
from audio_sync import Match
from paath import Recital


class PredictiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.r = Recital(Path(temp.name)/"position.json")
        self.live = self.r.suggest
        self.book = self.live.matcher
        self.ids = self.book.ids
        self.r.update(dict(action="jump",step_id=self.ids[2596]))
        self.live.active = self.live.auto = True
        self.live.profile = "balanced"
        self.live.recognizer = self.r.live_engine("balanced")
        self.live.recognizer.session = object()
        self.now = time.monotonic()
        self.origin = self.now-16-ESTIMATE_GRACE-.1
        self.stream = self.fit()
        self.revision = self.live.revision

    def fit(self,mode="balanced",i=2596):
        stream = self.r.live_engine(mode).stream()
        stream.timing_id = self.ids[i]
        for p in (.11,.24,.36,.46):
            stream.timing.add(self.origin+16*p,p)
        return stream

    def finish(self,status="quiet",match=None):
        w = AudioWindow(bytes(32000),16000,1,self.now)
        self.live.finish(threading.Event(),self.revision,w,0,match,0,io.StringIO(),"test",
                         self.origin,status,tracking=self.stream)

    def test_grace_period_and_silent_response(self):
        for i in range(17):
            break_audio(self.stream,self.origin+8.1+i*.5)
        self.assertIsNone(self.stream.estimate(self.book,self.ids[2596],self.now-.2))
        self.finish()
        self.assertEqual(self.live.passage_id,self.ids[2597])
        self.assertEqual(self.r.read(tv=True)["tracking_light"],"estimated")
        self.finish()
        self.assertEqual(self.live.passage_id,self.ids[2597])
        self.assertIsNone(self.fit().deadline(self.book,self.ids[2597],self.now))
        self.r.update(dict(action="previous"))
        self.assertIsNone(self.r.read(tv=True)["tracking_light"])

    def test_suggest_requires_operator(self):
        self.live.auto = False
        self.finish()
        self.assertEqual(self.live.passage_id,self.ids[2596])
        self.assertTrue(self.live.snapshot()["proposal_estimated"])
        self.assertEqual(self.live.snapshot()["proposal"]["id"],self.ids[2597])

    def test_microphone_change_keeps_pace_without_cross_mic_words_or_pitch(self):
        self.live.profile = "very_aggressive"
        self.live.recognizer = self.r.live_engine(self.live.profile)
        self.stream = self.fit(self.live.profile)
        s = self.stream
        s.tune.frames.append((self.now,100,5))
        s.previous = (self.ids[2596],self.now-.5,[1])
        s.progress = 98
        s.change_input()
        self.assertFalse(s.tune.frames)
        self.assertIsNone(s.previous)
        self.assertIsNone(s.progress)
        self.finish()
        self.assertEqual(self.live.passage_id,self.ids[2597])
        self.finish()
        self.assertEqual(self.live.passage_id,self.ids[2597])

    def test_slow_decode_discards_seam_but_device_gap_discards_pace(self):
        s = self.stream
        w = AudioWindow(bytes(51200),16000,1,self.now)
        s.previous = (self.ids[2596],self.now-1.45,[1]*79)
        current = [2]*79
        self.assertIs(s.join(self.ids[2596],w,current),current)
        self.assertIsNotNone(s.deadline(self.book,self.ids[2596],self.now))
        s.previous = (self.ids[2596],self.now-2.5,current)
        s.join(self.ids[2596],w,current)
        self.assertFalse(s.timing.points)
        self.assertIsNone(s.deadline(self.book,self.ids[2596],self.now))

    def test_reply_cannot_drive_auto(self):
        match = Match(self.ids[2596],self.ids[2597],0,0,None,"reply_estimate")
        self.finish("listening",match)
        self.assertEqual(self.live.passage_id,self.ids[2596])
        self.live.auto = False
        self.finish("listening",match)
        self.assertTrue(self.live.snapshot()["proposal_estimated"])
        self.assertEqual(self.live.snapshot()["proposal"]["id"],self.ids[2597])

    def test_speech_wins_and_relocks(self):
        self.finish("listening",Match(self.ids[2596],self.ids[2597],6,1,None))
        self.assertEqual(self.r.read(tv=True)["tracking_light"],"confirmed")
        self.live.since = self.live.last_heard = self.now-6
        self.assertEqual(self.r.read(tv=True)["tracking_light"],"lost")
        self.live.stop()
        self.assertIsNone(self.r.read(tv=True)["tracking_light"])

    def test_melody_suggestion_and_auto_move_are_yellow_and_manual_resets(self):
        self.live.profile = "very_aggressive"
        self.live.recognizer = self.r.live_engine("very_aggressive",False)
        self.stream = self.live.recognizer.stream()
        match = Match(self.ids[2596],self.ids[2597],0,0,None,"tune_return")
        self.live.auto = False
        self.finish("listening",match)
        self.assertEqual(self.live.passage_id,self.ids[2596])
        self.assertTrue(self.live.snapshot()["melody"])
        self.assertTrue(self.live.snapshot()["proposal_estimated"])
        self.live.auto = True
        self.finish("listening",match)
        self.assertEqual(self.live.passage_id,self.ids[2597])
        self.assertTrue(self.live.snapshot()["melody"])
        self.assertEqual(self.r.read(tv=True)["tracking_light"],"estimated")
        self.r.update(dict(action="previous"))
        self.finish("listening",match)
        self.assertEqual(self.live.passage_id,self.ids[2596])
        self.assertFalse(self.live.snapshot()["melody"])

    def test_interrupt_refrain_and_manual_seek_cancel(self):
        self.finish("interrupted")
        self.assertEqual(self.r.read(tv=True)["tracking_light"],"lost")
        self.finish("refrain")
        self.assertEqual(self.live.passage_id,self.ids[2596])
        self.r.update(dict(action="previous"))
        self.finish()
        self.assertEqual(self.live.passage_id,self.ids[2595])

    def test_timing_is_independent_and_cancels_stale_results(self):
        def change(action,**fields):
            return self.r.update_suggest(dict(action=action,instance=self.live.instance,
                revision=self.live.revision,**fields),phone=True)["suggest"]
        self.assertNotIn("predictive",self.r.engines)
        session = self.live.recognizer.session
        for mode in ("safe","balanced","aggressive","very_aggressive"):
            change("mode",engine=mode)
            for enabled in (False,True):
                snap = change("fallback",enabled=enabled)
                self.assertEqual(snap["profile"],mode)
                self.assertIs(snap["timed_fallback"],enabled)
                self.assertIs(self.live.recognizer.session,session)
                self.assertEqual(self.live.recognizer.prediction,mode)
                self.assertTrue(self.live.auto)
                self.assertIs(bool(self.fit(mode).estimate(self.book,self.ids[2596],self.now)),enabled)
        change("fallback",enabled=False)
        self.finish()
        self.assertEqual(self.live.passage_id,self.ids[2596])
        self.assertIsNone(self.live.deadline)
        with self.assertRaises(ValueError):
            change("fallback",enabled="yes")

    def test_repeats_pauses_and_manual_forms(self):
        for i in (0,17,18):
            self.assertIsNone(self.fit(i=i).estimate(self.book,self.ids[i],self.now))
        self.stream.timing.add(self.now-1,.13)
        self.assertIsNone(self.stream.estimate(self.book,self.ids[2596],self.now))
        t = self.fit().timing
        t.voice(self.origin+7)
        for i in range(6):
            t.quiet(self.origin+7.5+i*.5)
        t.voice(self.origin+11)
        self.assertIsNone(t.forecast(self.now))

    def test_no_endless_moves_from_history_or_silence(self):
        t = TurnTiming()
        t.recent=(16,)
        self.assertIsNone(t.forecast(self.now))
        t.voice(self.origin+1)
        t.voice(self.origin+7.9)
        for i in range(17):
            t.quiet(self.origin+8.28+i*.5)
        self.assertAlmostEqual(t.forecast(self.now),self.now-.1)
        self.stream.timing=t
        self.assertTrue(self.stream.estimate(self.book,self.ids[2596],self.now))
        self.assertFalse(carry_rhythm(self.stream,self.book,self.ids[2596],self.ids[2597]))
        self.assertIsNone(self.stream.estimate(self.book,self.ids[2596],self.now))
