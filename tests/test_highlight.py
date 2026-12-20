"""Live word highlight: word map, pace and what the TV receives."""

import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import paath
from audio_sync import SYNC_FORMS
from reading_track import HOLD_AFTER, ReadingPace, build_track, load_boxes

BOXES = load_boxes(paath.ROOT / "word-boxes.json")


class WordMapTest(unittest.TestCase):
    def setUp(self):
        self.recital = paath.Recital(Path(tempfile.mkdtemp()) / "position.json")

    def test_tracked_passages_have_a_word_map(self):
        tracked = [s for s in self.recital.steps if s["form"] in SYNC_FORMS and s.get("lines")]
        mapped = [s for s in tracked if build_track(s, BOXES.get(s["id"]))]
        self.assertGreater(len(mapped) / len(tracked), 0.99)

    def test_marks_run_in_reading_order(self):
        step = self.recital.steps[self.recital.indices["baal-p0034-03"]]
        track = build_track(step, BOXES[step["id"]])
        self.assertEqual(len(track), len(step["lines"]))
        marks = [mark for row in track for mark in row["marks"]]
        progress = [p for p, _ in marks]
        self.assertEqual(progress, sorted(progress))
        self.assertEqual((progress[0], progress[-1]), (0, 1))
        for row in track:
            xs = [x for _, x in row["marks"]]
            self.assertEqual(xs, sorted(xs))
            self.assertTrue(0 <= xs[0] and xs[-1] <= 1000)

    def test_missing_boxes_mean_no_highlight(self):
        step = self.recital.steps[self.recital.indices["baal-p0034-03"]]
        self.assertIsNone(build_track(step, None))
        self.assertIsNone(build_track(step, BOXES[step["id"]][:1]))


class PaceTest(unittest.TestCase):
    def test_learns_steady_pace(self):
        reading = ReadingPace()
        reading.move_to("a", now=0)
        for i in range(8):
            reading.hear(0.1 * i / 2, at=i / 2)  # 0.1 of a passage per second
        self.assertAlmostEqual(reading.pace, 0.1, places=2)

    def test_pace_carries_to_next_passage(self):
        reading = ReadingPace()
        reading.move_to("a", now=0)
        for i in range(6):
            reading.hear(0.05 * i, at=i)
        reading.move_to("b", now=10)
        self.assertEqual((reading.fraction, reading.heard), (0.0, False))
        self.assertIsNotNone(reading.pace)

    def test_repeat_restarts_measurement_without_reversing_pace(self):
        reading = ReadingPace()
        reading.move_to("a", now=0)
        for i in range(6):
            reading.hear(0.1 * i, at=i)
        pace = reading.pace
        reading.hear(0.1, at=6)  # singers went back to the start of the line
        self.assertEqual(reading.fraction, 0.1)
        self.assertEqual(reading.pace, pace)

    def test_pause_and_stale_audio(self):
        reading = ReadingPace()
        reading.move_to("a", now=0)
        reading.hear(0.3, at=1)
        revision = reading.revision
        reading.pause()
        self.assertTrue(reading.snapshot(now=2)["paused"])
        self.assertGreater(reading.revision, revision)
        self.assertFalse(reading.hear(0.4, at=0.5))  # older audio is ignored
        reading.hear(0.4, at=2)
        self.assertFalse(reading.snapshot(now=2)["paused"])

    def test_runs_ahead_only_while_singing(self):
        reading = ReadingPace()
        reading.move_to("a", now=0)
        for i in range(5):
            reading.hear(0.1 * i, at=i)          # pace 0.1/s, last located 0.4 at 4 s
        self.assertAlmostEqual(reading.projected(6), 0.6)
        reading.pause(now=6)                     # silence: freeze where it is
        self.assertAlmostEqual(reading.snapshot(now=9)["fraction"], 0.6)
        self.assertAlmostEqual(reading.projected(9), 0.6)
        reading.resume(now=9)                    # singing again, nothing located
        self.assertAlmostEqual(reading.projected(10), 0.7)
        # Allowance is HOLD_AFTER seconds of singing in total: 2 used, 4 left.
        self.assertAlmostEqual(reading.projected(30), 0.6 + 0.1 * (HOLD_AFTER - 2))
        reading.hear(0.5, at=31)                 # a located point refills it
        self.assertEqual(reading.snapshot(now=31)["hold_after"], HOLD_AFTER)

    def test_pace_is_bounded(self):
        reading = ReadingPace()
        reading.move_to("a", now=0)
        for i in range(5):
            reading.hear(min(1, 0.9 * i), at=i)  # implausibly fast jumps
        self.assertLessEqual(reading.pace, 1 / 3)


class TvReadingTest(unittest.TestCase):
    def setUp(self):
        self.recital = paath.Recital(Path(tempfile.mkdtemp()) / "position.json")
        with self.recital.lock:
            self.recital.set_position(self.recital.indices["baal-p0034-03"])

    def hear(self, progress):
        heard = SimpleNamespace(progress=progress, progress_at=time.monotonic())
        with self.recital.lock:
            self.recital.suggest.note_reading("listening", heard)

    def test_manual_mode_sends_nothing(self):
        self.assertIsNone(self.recital.read(tv=True)["reading"])

    def test_listening_sends_progress_and_word_map(self):
        self.recital.suggest.active = True
        self.hear(40)
        reading = self.recital.read(tv=True)["reading"]
        self.assertEqual(reading["step_id"], "baal-p0034-03")
        self.assertAlmostEqual(reading["fraction"], 0.4)
        self.assertEqual(reading["hold_after"], HOLD_AFTER)
        self.assertTrue(reading["track"])

    def test_new_progress_wakes_a_waiting_tv(self):
        self.recital.suggest.active = True
        cursor = self.recital.read(tv=True)["cursor"]
        result = []
        waiter = threading.Thread(target=lambda: result.append(self.recital.read(tv=True, after=cursor)))
        started = time.monotonic()
        waiter.start()
        time.sleep(0.1)
        self.hear(55)
        waiter.join(2)
        self.assertLess(time.monotonic() - started, 0.9)  # woke before the 1 s heartbeat
        self.assertAlmostEqual(result[0]["reading"]["fraction"], 0.55)

    def test_switch_turns_highlight_off_for_tv(self):
        self.recital.suggest.active = True
        self.hear(40)
        before = self.recital.read(tv=True)["cursor"]
        state = self.recital.update_suggest({"action": "highlight", "enabled": False})
        self.assertFalse(state["highlight"])
        self.assertIsNone(state["reading"])
        self.assertNotEqual(state["cursor"], before)
        with self.assertRaises(ValueError):
            self.recital.update_suggest({"action": "highlight", "enabled": "yes"})

    def test_moving_on_restarts_the_highlight(self):
        self.recital.suggest.active = True
        self.hear(80)
        self.recital.update({"action": "next"})
        reading = self.recital.read(tv=True)["reading"]
        self.assertEqual(reading["fraction"], 0)
        self.assertFalse(reading["heard"])

    def test_book_progress(self):
        state = self.recital.read(tv=True)
        self.assertGreater(state["book_progress"], 0)
        self.assertLess(state["book_progress"], 0.05)


if __name__ == "__main__":
    unittest.main()
