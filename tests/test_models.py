"""Model selection and lifecycle checks. No microphones or live position."""
import tempfile
import unittest
import wave
from pathlib import Path

from audio_input import AudioWindow, LocalWhisper
from paath import Recital, ROOT


class ModelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"isolated.json"
        self.recital = Recital(self.path,rehearsal=True)
        self.live = self.recital.suggest

    def choose(self,key):
        return self.recital.update_suggest(dict(action="choose",engine=key,
            instance=self.live.instance,revision=self.live.revision),phone=True)

    def test_selection_only_and_stale_commands(self):
        old = self.live.revision
        self.choose("balanced")
        self.assertEqual(self.recital.read(operator=True)["suggest"]["profile"],"balanced")
        for key in ("recording","../other","whisper-unknown"):
            with self.assertRaises(ValueError):
                self.choose(key)
        with self.assertRaises(ValueError):
            self.recital.update_suggest(dict(action="choose",engine="safe",
                instance=self.live.instance,revision=old))
        self.assertFalse(self.live.active)
        self.assertFalse(self.path.exists())
        self.assertIsNone(self.live.worker)

    def test_missing_files(self):
        self.recital.engines["whisper-base"] = LocalWhisper("base",self.path.parent)
        with self.assertRaises(ValueError):
            self.choose("whisper-base")
        self.assertFalse(self.live.active)

    @unittest.skipUnless((ROOT/"rehearsal/pickup/a/reader.wav").is_file() and
                         all(LocalWhisper(size).installed() for size in ("base","small")),
                         "Needs the optional local model files and tuning recording")
    def test_real_model_replay_and_cleanup(self):
        with wave.open(str(ROOT/"rehearsal/pickup/a/reader.wav")) as sound:
            sound.setpos(7*16000)
            sample = AudioWindow(sound.readframes(5*16000),16000,1,5)
        lab = self.recital.lab
        key = lab.add(sample.wav())["key"]
        ref = lab.save(dict(key=key,data=dict(schema=1,reader="Local model test",split="tuning",
            audio_sha256=key,marks=[dict(at_s=.1,passage_id=self.live.matcher.ids[2596])],intervals=[])))
        for name in ("whisper-base","whisper-small"):
            self.assertEqual(self.choose(name)["suggest"]["profile"],name)
            lab.begin(dict(**ref,action="score",prediction=name))
            lab.worker.join(30)
            job = lab.status()
            self.assertEqual(job["status"],"finished",job.get("error"))
            self.assertIn(name,job["result"]["version"])
            self.assertFalse(self.path.exists())
            self.assertFalse(self.live.active)
        self.assertEqual(len(lab.details(**ref)["reports"]),2)
