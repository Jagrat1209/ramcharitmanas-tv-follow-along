"""No live device, model weights or Paath state required."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from alignment import HindiAlignment, TurnTiming, SUNG_HOLDS, sung_opening, after_missing_line
from audio_input import AudioWindow, AudioError, break_audio
from audio_sync import Matcher
from mic_bank import MicBank, selected_devices
from paath import Recital, ROOT

try:
    import numpy as np
except ImportError:
    np = None

BOOK = Matcher(sorted(json.loads((ROOT/"passages.json").read_bytes())["passages"],key=lambda s:s["order"]))
INPUTS = [dict(id=i,name=n,host="Windows WASAPI") for i,n in enumerate(["K9","Other","Laptop"])]
COMMAND = dict(device=0,input_name="K9",input_host="Windows WASAPI",
               additional_inputs=[dict(role="pickup",**INPUTS[1]),dict(role="room",**INPUTS[2])])


class Device:
    def __init__(self,device,canceled=None):
        self.device = device
        self.pcm = bytes(32000)
        self.closed = self.lost = False

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.closed = True

    def interrupted(self,end):
        return self.lost

    def window(self,since):
        if self.lost:
            raise AudioError("Test unplug")
        return AudioWindow(self.pcm,16000,1,time.monotonic())


class TimingTests(unittest.TestCase):
    def test_threshold_trial_is_opt_in_and_does_not_change_the_default(self):
        trial = HindiAlignment(prediction="sensitive")
        self.assertEqual(trial.thresholds,(2.7,2.7,.6))
        for policy in ("guarded","alternating","paced"):
            self.assertEqual(HindiAlignment(prediction=policy).thresholds,(3.65,4.8,1.45))

    def test_position_inheritance(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            (folder/"passages.json").write_bytes((ROOT/"passages.json").read_bytes())
            for i,tag in enumerate(("v2.6.2","v3.0"),14):
                (folder/f"position-{tag}.json").write_text(json.dumps(dict(step_id=BOOK.ids[i])))
            with patch("paath.ROOT",folder), patch("paath.DEFAULT_STATE",folder/"position-v3.1.json"):
                r = Recital(None)
                self.assertEqual(r.read()["current"]["id"],BOOK.ids[15])
                r.update(dict(action="next"))
                self.assertEqual(Recital(None).read()["current"]["id"],BOOK.ids[16])
                self.assertEqual(json.loads((folder/"position-v3.0.json").read_bytes())["step_id"],BOOK.ids[15])

    def test_clock_follows_local_rate_and_resets_on_repetition(self):
        for period in (12,16,20):
            t = TurnTiming()
            for p in (.10,.21,.32,.41):
                t.add(4+p*period,p)
            self.assertAlmostEqual(t.due,4+period)
            self.assertTrue(t.near(4+period))
            self.assertFalse(t.near(7+period))
            t.add(5+.41*period,.11)
            self.assertIsNone(t.due)

    def test_an_unheard_line_requires_returning_sounds(self):
        s = HindiAlignment(prediction="alternating").stream()
        for p in (.15,.26,.38,.49):
            s.timing.add(16*p,p)
        self.assertTrue(break_audio(s))
        self.assertTrue(s.timing.near(16))
        for text in ("","राम राम","भर",*SUNG_HOLDS,*BOOK.steps[BOOK.ids[2596]]["lines"]):
            self.assertIsNone(sung_opening(BOOK,2596,text,True))
        self.assertIsNone(sung_opening(BOOK,2596,"भरहिं",False))
        # The refrain "संभारी हरहु" also contains these three consonants.
        self.assertIsNone(sung_opening(BOOK,2596,"भरहिं",True))
        self.assertIsNone(sung_opening(BOOK,2611,"जाति पा",False))
        cue = sung_opening(BOOK,2611,"जाति पा",s.timing.near(16.5))
        self.assertEqual((cue.cue,cue.passage_id),("timed_return",BOOK.ids[2612]))
        s.clear()
        self.assertFalse(s.timing.near(16.5))

    def test_alternating_rejects_duplicate_or_disappeared_inputs(self):
        self.assertEqual(selected_devices(COMMAND,lambda:INPUTS),dict(primary=0,pickup=1,room=2))
        for extras in ([dict(INPUTS[0],role="room")], [{"role":"other"}], [], ['x']):
            with self.assertRaises(ValueError):
                selected_devices(dict(COMMAND,additional_inputs=extras),lambda:INPUTS if extras else [])
        self.assertEqual(selected_devices(dict(device=0),lambda:[]),0)

    def test_gap_uses_recent_silence_and_vowel_to_reject_refrain(self):
        s = HindiAlignment(prediction="alternating").stream()
        for p in (.1,.23,.34,.45):
            s.timing.add(16*p,p)
        for t in range(16,32):
            break_audio(s,t/2)
        self.assertTrue(s.timing.returning(16.6))
        self.assertFalse(s.timing.returning(18.1))
        self.assertEqual(after_missing_line(BOOK,2596,"बहरा हीी").cue,"return_after_gap")
        for bad in ("भारी ह","राम राम","बरा हा","जय जय",*SUNG_HOLDS):
            self.assertIsNone(after_missing_line(BOOK,2596,bad))
        s.clear()
        self.assertFalse(s.timing.returning(16.6))

    def test_sparse_locations_require_a_sustained_gap(self):
        clock = TurnTiming()
        clock.add(4,.25)
        clock.add(4.8,.30)
        clock.quiet(8.28)
        self.assertIsNone(clock.due)
        for i in range(1,16):
            clock.quiet(8.28+i*.5)
        self.assertAlmostEqual(clock.due,16)
        self.assertTrue(clock.returning(16.8))
        self.assertFalse(clock.returning(18))


@unittest.skipIf(np is None,"Optional NumPy unavailable")
class RoutingTests(unittest.TestCase):
    def test_one_feed_at_a_time_failover_and_cleanup(self):
        ids = selected_devices(COMMAND,lambda:INPUTS)
        signal = np.tile(np.repeat([120,530,1400,360,180],320),10).astype("<i2").tobytes()
        with MicBank(ids,None,Device) as bank:
            m = bank.mics
            m["room"].pcm = np.full(16000,6500,dtype="<i2").tobytes()
            m["primary"].pcm = signal
            self.assertEqual(bank.window(0).pcm,signal)
            self.assertEqual(bank.selected,"primary")
            m["primary"].pcm = bytes(32000)
            m["pickup"].pcm = signal
            self.assertEqual(bank.window(0).pcm,signal)
            self.assertEqual(bank.selected,"pickup")
            self.assertTrue(bank.switched)
            m["pickup"].lost = True
            bank.window(0)
            self.assertEqual(bank.selected,"room")
            self.assertTrue(bank.lost_source)
            self.assertIsNone(bank.levels["pickup"])
            for mic in m.values():
                mic.lost = True
            self.assertRaises(AudioError,bank.window,0)
        self.assertTrue(all(mic.closed for mic in m.values()))

    def test_partial_open_failure_releases_prior_stream(self):
        first = Device(0)
        def factory(device,cancel):
            if device:
                raise AudioError("unavailable")
            return first
        self.assertRaises(AudioError,MicBank,dict(primary=0,room=2),None,factory)
        self.assertTrue(first.closed)

    def test_multi_input_test_cannot_move(self):
        with tempfile.TemporaryDirectory() as scratch, patch("paath.input_devices",return_value=INPUTS):
            path = Path(scratch)/"save.json"
            r = Recital(path,rehearsal=True)
            r.suggest.microphone = Device
            before = r.read()["current"]
            r.update_suggest(dict(COMMAND,action="test-input",revision=r.suggest.revision))
            try:
                for _ in range(60):
                    state = r.read(operator=True)["suggest"]
                    if state["input_levels"]:
                        break
                    time.sleep(.03)
                self.assertEqual(len(state["input_levels"]),3)
                self.assertFalse(state["auto"])
                self.assertEqual(before,r.read()["current"])
                self.assertFalse(path.exists())
            finally:
                r.update_suggest({"action":"stop"})
                r.suggest.worker.join(2)

