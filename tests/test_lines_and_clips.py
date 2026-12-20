"""Line display, singer changes, detection figures and training clips."""

import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import paath
from training_clips import RATE, Recorder, read_mu_law_wav
from voice_turns import TurnCheck, VoiceTurns


def voice(f0, tilt, seconds, seed):
    """A crude sung vowel: harmonics of a wandering pitch with a spectral tilt."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * RATE)) / RATE
    pitch = f0 * 2 ** (0.15 * np.sin(2 * np.pi * 0.7 * t + seed))
    phase = 2 * np.pi * np.cumsum(pitch) / RATE
    wave = sum(np.sin(k * phase) / k ** tilt for k in range(1, 30))
    envelope = 0.6 + 0.4 * np.abs(np.sin(2 * np.pi * 2.5 * t))  # syllables
    return (0.1 * wave * envelope + 0.002 * rng.normal(size=len(t))).astype("float32")


class VoiceTurnsTest(unittest.TestCase):
    def test_finds_changes_between_two_different_voices(self):
        parts, changes, clock = [], [], 0.0
        for i in range(14):
            a = i % 2 == 0
            seg = voice(130 if a else 210, 1.0 if a else 2.2, 4.5, i)
            if i:
                changes.append(clock)
            parts += [seg, np.zeros(int(0.25 * RATE), "float32")]
            clock += 4.75
        audio = np.concatenate(parts)
        detector, found = VoiceTurns(), []
        for i in range(0, len(audio), 5120):
            piece = audio[i:i + 5120]
            found += detector.feed(piece, (i + len(piece)) / RATE)
        hits = [t for t in found if any(abs(t - c) <= 0.8 for c in changes)]
        self.assertGreaterEqual(len(hits), 4)
        self.assertLessEqual(len(found) - len(hits), 1)

    def test_one_voice_gives_few_changes(self):
        audio = np.concatenate([voice(140, 1.2, 4.5, i) for i in range(10)])
        detector, found = VoiceTurns(), []
        for i in range(0, len(audio), 5120):
            found += detector.feed(audio[i:i + 5120], (i + 5120) / RATE)
        self.assertLessEqual(len(found), 2)


class TurnCheckTest(unittest.TestCase):
    def test_trusted_only_after_enough_right_answers(self):
        check = TurnCheck()
        bounds = {0: [0, 0.5], 1: [0, 0.5]}
        t = 0.0
        for n in range(5):
            check.located(t + 1, 0, 0.40)
            check.located(t + 2.5, 0, 0.62)         # crossed line 2 at t + 2
            check.reported(t + 2, bounds)
            t += 10
        check.settle(t + 10)
        self.assertFalse(check.reliable())        # five is not yet enough
        check.located(t + 1, 0, 0.9)
        check.located(t + 2.5, 1, 0.1)            # next passage began
        check.reported(t + 2, bounds)
        check.settle(t + 10)
        self.assertTrue(check.reliable())

    def test_changes_inside_a_line_lose_trust(self):
        check = TurnCheck()
        bounds = {0: [0, 0.5]}
        for n in range(8):
            t = n * 10
            check.located(t + 1, 0, 0.15)
            check.located(t + 2.5, 0, 0.30)       # same line: no change of singer
            check.reported(t + 2, bounds)
        check.settle(200)
        self.assertFalse(check.reliable())
        self.assertEqual(check.summary()["recent_hits"], 0)


class RecorderTest(unittest.TestCase):
    def setUp(self):
        self.recital = paath.Recital(Path(tempfile.mkdtemp()) / "position.json")
        self.root = Path(tempfile.mkdtemp()) / "training-data"
        self.recorder = Recorder(self.root, self.recital.suggest.matcher)

    def feed(self, seconds, now, loud=True):
        samples = (0.3 * np.sin(np.arange(int(seconds * RATE)) / 5) if loud
                   else np.zeros(int(seconds * RATE))).astype("float32")
        for i in range(0, len(samples), 3200):
            self.recorder.feed(samples[i:i + 3200], now + (i + 3200) / RATE, loud)

    def manifest(self):
        self.recorder.queue.join()
        (session,) = self.root.iterdir()
        return session, [json.loads(line) for line in (session / "manifest.jsonl").read_text("utf-8").splitlines()]

    def test_one_labelled_clip_per_passage(self):
        r = self.recorder
        r.start("baal-p0034-03", "primary")
        t0 = time.monotonic()
        self.feed(6, t0)
        r.located(t0 + 3, 0.4)
        r.passage("baal-p0034-04", "auto_words", now=t0 + 6)
        self.feed(5, t0 + 6)
        r.stop(now=t0 + 11)
        session, lines = self.manifest()
        self.assertEqual([x["passage_id"] for x in lines], ["baal-p0034-03", "baal-p0034-04"])
        first = lines[0]
        self.assertEqual(first["lines"], self.recital.steps[self.recital.indices["baal-p0034-03"]]["lines"])
        self.assertEqual((first["entered_by"], first["left_by"]), ("start", "auto_words"))
        self.assertTrue(first["next_text"])
        self.assertEqual(lines[1]["left_by"], "stopped")
        self.assertGreater(lines[1]["lead_s"], 1.0)  # kept a little from before the move
        audio = read_mu_law_wav(session / first["clip"])
        self.assertAlmostEqual(len(audio) / RATE, first["duration_s"], places=1)
        self.assertGreater(float(np.abs(audio).max()), 0.2)

    def test_silence_is_not_kept_and_going_back_marks_rejects(self):
        r = self.recorder
        r.start("baal-p0034-03")
        t0 = time.monotonic()
        self.feed(4, t0, loud=False)                       # nobody singing
        r.passage("baal-p0034-04", "operator_next", now=t0 + 4)
        self.feed(5, t0 + 4)
        r.passage("baal-p0034-05", "auto_words", now=t0 + 9)
        self.feed(3, t0 + 9)
        r.passage("baal-p0034-04", "operator_back", now=t0 + 12)  # that move was wrong
        self.feed(3, t0 + 12)
        r.stop(now=t0 + 15)
        _, lines = self.manifest()
        clips = [x for x in lines if "clip" in x]
        self.assertEqual([x["passage_id"] for x in clips], ["baal-p0034-04", "baal-p0034-05", "baal-p0034-04"])
        self.assertIn("reject", clips[1])
        correction = [x for x in lines if x.get("event") == "correction"]
        self.assertEqual(correction[0]["reject"], [Path(clips[0]["clip"]).name])


class DetectionFiguresTest(unittest.TestCase):
    def setUp(self):
        self.recital = paath.Recital(Path(tempfile.mkdtemp()) / "position.json")
        self.live = self.recital.suggest
        self.live.recorder = None
        with self.recital.lock:
            self.recital.set_position(self.recital.indices["baal-p0034-03"])
        self.live.active = True

    def test_counts_lines_and_words_heard(self):
        with self.recital.lock:
            self.live.shown_since -= 10
            now = time.monotonic()
            for k, progress in enumerate((5, 12, 20, 33)):  # only the first line was heard
                self.live.note_reading("listening", SimpleNamespace(progress=progress, progress_at=now + k))
            self.live.voice_heard = True
            self.live.move_cause = "auto_words"
            self.recital.set_position(self.recital.index + 1)
        stats = self.live.stats_view()
        self.assertEqual((stats["lines"], stats["lines_detected"], stats["lines_pct"]), (2, 1, 50))
        self.assertGreater(stats["words"], stats["words_detected"])
        self.assertEqual(stats["moves"], {"auto_words": 1})
        self.recital.update({"action": "previous"})
        self.assertEqual(self.live.stats_view()["moves"].get("operator_back"), 1)
        self.assertIn("stats", self.recital.read(operator=True)["suggest"])


class SingerChangeUseTest(unittest.TestCase):
    def setUp(self):
        self.recital = paath.Recital(Path(tempfile.mkdtemp()) / "position.json")
        self.live = self.recital.suggest
        self.live.recorder = None
        self.live.active = self.live.auto = True
        self.live.turn_check.reliable = lambda: True

    def at(self, step_id, fraction):
        with self.recital.lock:
            self.recital.set_position(self.recital.indices[step_id])
            now = time.monotonic()
            reading = self.live.reading
            reading.pace, reading.fraction, reading.at, reading.paused = 0.08, fraction, now, False
        return now

    def test_second_singer_moves_the_highlight_to_line_two(self):
        now = self.at("baal-p0034-03", 0.35)
        with self.recital.lock:
            self.live.note_turns([now], now)
            self.assertAlmostEqual(self.live.reading.fraction, 0.51, places=2)

    def test_first_singer_back_means_the_passage_is_over(self):
        now = self.at("baal-p0034-03", 0.85)
        with self.recital.lock:
            self.live.note_turns([now], now)
            revision = self.live.revision
        window = SimpleNamespace(start=now - 3, end=now)
        log = open(Path(tempfile.mkdtemp()) / "log.jsonl", "a", encoding="utf-8")
        self.addCleanup(log.close)
        self.live.finish(threading.Event(), revision, window, 0.2, None, 0.1, log, "s", now - 9,
                         "listening", None, None, None)
        self.assertEqual(self.recital.steps[self.recital.index]["id"], "baal-p0034-04")
        self.assertEqual(self.live.stats["moves"].get("auto_singer"), 1)

    def test_never_out_of_a_doha_on_a_singer_change(self):
        now = self.at("baal-p0035-01", 0.9)
        with self.recital.lock:
            self.live.note_turns([now], now)
            self.assertIsNone(self.live.paced_end(now))

    def test_untrusted_changes_do_nothing(self):
        self.live.turn_check.reliable = lambda: False
        now = self.at("baal-p0034-03", 0.35)
        with self.recital.lock:
            self.live.note_turns([now], now)
            self.assertAlmostEqual(self.live.reading.fraction, 0.35)


class AfterDohaTest(unittest.TestCase):
    def test_one_chance_match_after_a_doha_does_not_move(self):
        from audio_sync import Match
        recital = paath.Recital(Path(tempfile.mkdtemp()) / "position.json")
        live = recital.suggest
        live.recorder = None
        live.auto = True
        with recital.lock:
            recital.set_position(recital.indices["baal-p0035-01"])
            match = Match("baal-p0035-01", "baal-p0035-02", 4.1, 2.0, None)
            self.assertTrue(live.held_after_doha(match, 100.0))    # first hearing: wait
            self.assertTrue(live.held_after_doha(match, 100.2))    # too soon to count
            self.assertFalse(live.held_after_doha(match, 100.9))   # heard again: move
            self.assertTrue(live.held_after_doha(match, 110.0))    # too late: starts again
            recital.set_position(recital.indices["baal-p0034-03"])
            self.assertFalse(live.held_after_doha(Match("baal-p0034-03", "baal-p0034-04", 4.1, 2.0, None), 1.0))


class LineStyleTest(unittest.TestCase):
    def test_operator_can_choose_whole_lines(self):
        recital = paath.Recital(Path(tempfile.mkdtemp()) / "position.json")
        with recital.lock:
            recital.set_position(recital.indices["baal-p0034-03"])
        state = recital.update_suggest({"action": "highlight", "enabled": True, "style": "line"})
        self.assertEqual(state["highlight_style"], "line")
        with self.assertRaises(ValueError):
            recital.update_suggest({"action": "highlight", "enabled": True, "style": "letters"})
        recital.suggest.active = True
        with recital.lock:
            recital.suggest.note_reading("listening", SimpleNamespace(progress=30, progress_at=time.monotonic()))
        self.assertEqual(recital.read(tv=True)["reading"]["style"], "line")


if __name__ == "__main__":
    unittest.main()
