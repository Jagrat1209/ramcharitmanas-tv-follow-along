import json
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from alignment import CONSONANTS, GROUP, HindiAlignment, consonants
from audio_input import AudioWindow
from audio_sync import Matcher
from paath import HOST, ROOT, PaathHandler, PaathServer, Recital, local_server
from rehearsal_player import PracticeInput, RecordingMatch, RECORDING, score_for_player

try:
    import numpy as np
except ImportError:
    np = None


STEPS = sorted(json.loads((ROOT / "passages.json").read_text(encoding="utf-8"))["passages"],
               key=lambda step: step["order"])
START = "baal-chaupai-p019-01"
NEXT = "baal-chaupai-p019-03"


class LauncherTests(unittest.TestCase):
    def listener(self, app_id):
        server = PaathServer((HOST, 0), PaathHandler)
        server.recital = None  # The fixture only answers /api/health.
        server.app_id = app_id
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        return server

    def test_conflict_fallback_then_reopen_with_original_port_free(self):
        old = self.listener("old-session")
        preferred = old.server_port
        current, fallback = local_server((preferred, 0), "new-session")
        self.assertIsNotNone(current)
        self.assertNotEqual(preferred, fallback)
        current.recital = None
        current.app_id = "new-session"
        self.addCleanup(current.server_close)
        threading.Thread(target=current.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(current.shutdown)
        self.assertEqual(local_server((preferred, fallback), "new-session"), (None, fallback))
        self.assertEqual(local_server((preferred,), "old-session"), (None, preferred))
        old.shutdown()
        old.server_close()
        self.assertEqual(local_server((preferred, fallback), "new-session"), (None, fallback))
        with PaathServer((HOST, preferred), PaathHandler):
            pass

    def test_explicit_port_never_reuses_other_session(self):
        server = self.listener("other-session")
        with self.assertRaisesRegex(OSError, "in use"):
            local_server((server.server_port,), "requested-session")
DOHA = "baal-doha-01"


class RehearsalTests(unittest.TestCase):
    def test_doha_navigation_follows_printed_order_and_resets_audio(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "isolated.json"
            recital = Recital(path, rehearsal=True)
            dohas = [step["id"] for step in STEPS if step["form"] == "दोहा"]
            recital.update({"action": "jump", "step_id": dohas[0]})
            self.assertFalse(recital.read()["has_previous_doha"])
            self.assertEqual(recital.update({"action": "previous_doha"})["current"]["id"], dohas[0])
            recital.update({"action": "jump", "step_id": "baal-doha-10a"})
            revision = recital.suggest.revision
            self.assertEqual(recital.update({"action": "next_doha"})["current"]["id"], "baal-doha-10b")
            self.assertGreater(recital.suggest.revision, revision)
            self.assertEqual(recital.update({"action": "previous_doha"})["current"]["id"], "baal-doha-10a")
            recital.update({"action": "jump", "step_id": dohas[-1]})
            self.assertFalse(recital.read()["has_next_doha"])
            self.assertEqual(recital.update({"action": "next_doha"})["current"]["id"], dohas[-1])
            self.assertEqual(Recital(path).read()["current"]["id"], dohas[-1])

    def test_isolation_and_manual_fallback(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "temp.json"
            rehearsal = Recital(path, rehearsal=True)
            self.assertEqual(rehearsal.read()["current"]["id"], START)
            self.assertTrue(rehearsal.suggest.snapshot()["practice_enabled"])
            self.assertFalse(path.exists())
            rehearsal.engines["alignment"] = HindiAlignment(Path(scratch))
            rehearsal.update_suggest({"action": "start", "engine": "alignment", "device": 0,
                                      "revision": rehearsal.suggest.revision})
            rehearsal.suggest.worker.join(10)
            self.assertEqual(rehearsal.suggest.status, "unavailable")
            rehearsal.update({"action": "next"})
            ordinary = Recital(path)
            self.assertEqual(ordinary.read()["current"]["id"], NEXT)
            with self.assertRaises(ValueError):
                ordinary.update_suggest({"action": "practice", "revision": ordinary.suggest.revision})
            with self.assertRaises(ValueError):
                ordinary.update_suggest({"action": "start", "engine": "invalid"})

    @unittest.skipUnless(RECORDING.is_file(), "private WAV excluded from release ZIP")
    def test_score_is_bound_to_fixed_audio_and_book(self):
        matcher = Matcher(STEPS)
        score = score_for_player(matcher)
        self.assertEqual([b["passage_id"] for b in score["blocks"]], list(matcher.ids[14:19]))
        self.assertEqual(sum(len(b["phrases"]) for b in score["blocks"]), 18)
        self.assertEqual(score["blocks"][-1]["passage_id"], DOHA)
        self.assertLess(score["tail"]["start_s"], score["tail"]["mangal_s"])
        self.assertLess(score["tail"]["mangal_s"], score["duration"])


@unittest.skipIf(np is None, "optional NumPy missing")
class AcousticTests(unittest.TestCase):
    def setUp(self):
        self.matcher = Matcher(STEPS)
        model = self.model = HindiAlignment()
        model.np = np
        model.projection = np.vstack((np.zeros((4, len(CONSONANTS))), np.eye(len(CONSONANTS))))
        model.tokens = {i+4: group[0] for i, group in enumerate(CONSONANTS)}

    def frames(self, text, trailing=0):
        ids = [x for char in consonants(text) for x in (0, char + 4)] + [0] * trailing
        return np.eye(4 + len(CONSONANTS))[ids] * 20

    def test_ctc_peaks_compete_and_expire(self):
        emitted = self.frames("सुकृति संभु तन बिमल बिभूती")
        match, _, _ = self.model.score_frames(self.matcher, START, emitted)
        self.assertEqual(match.passage_id, NEXT)
        for sounds in ["बंदउँ गुरु पद पदुम परागा", "सुक", "श्रीगुर पद नख मनि"]:
            self.assertIsNone(self.model.score_frames(self.matcher, START, self.frames(sounds))[0])
        self.assertIsNone(self.model.score_frames(
            self.matcher, START, self.frames("सुकृति संभु तन बिमल बिभूती", 35))[0])
        verses = list(self.matcher.verses)
        verses[14] = verses[15]
        self.matcher.verses = verses
        self.assertIsNone(self.model.score_frames(self.matcher, START, emitted)[0])

    def test_ctc_refrain_and_manual_form(self):
        match, hold, _ = self.model.score_frames(self.matcher, DOHA, self.frames("मंगल भवन अमंगल हारी"))
        self.assertTrue(hold)
        self.assertIsNone(match)
        quiet = AudioWindow(bytes(32000), 16000, 1, 10)
        self.assertEqual(self.model.assess(self.matcher, STEPS[0]["id"], quiet), (None, False, ""))

    @unittest.skipUnless(RECORDING.is_file(), "private WAV excluded from release ZIP")
    def test_recording_match_uses_sound_independent_of_clock(self):
        engine = RecordingMatch(self.matcher)
        engine.check()
        with wave.open(str(RECORDING), "rb") as src:
            def probe(t, anchor=START):
                src.setpos(round((t - 1.4) * 16000))
                pcm = np.frombuffer(src.readframes(22400), dtype="<i2")
                # Unknown gain, shifted input clock and a stereo Windows input.
                stereo = np.repeat((pcm // 2).astype("<i2"), 2)
                return engine.assess(self.matcher, anchor, AudioWindow(stereo.tobytes(), 16000, 2, 900))
            self.assertEqual(probe(21.24)[0].passage_id, NEXT)
            self.assertIsNone(probe(12.3)[0])
            self.assertIsNone(probe(39.1)[0])
            self.assertIsNone(probe(21.24, NEXT)[0])
            self.assertTrue(probe(96.2, DOHA)[1])
        with patch("rehearsal_player.time.monotonic", return_value=100):
            practice = PracticeInput(engine, START)
        with patch("rehearsal_player.time.monotonic", return_value=122):
            window = practice.window(121.8, 1.4)
            self.assertLessEqual(window.duration, 0.2)
            self.assertGreaterEqual(window.start, 121.8)
            self.assertIsNone(engine.assess(self.matcher, START, window)[0])
