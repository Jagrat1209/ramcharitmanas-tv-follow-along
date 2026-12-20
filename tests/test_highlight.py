"""Live word highlight: word map, pace and what the TV receives."""

import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import paath
from audio_sync import SYNC_FORMS
import live_suggest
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

    def test_repeat_is_followed_once_confirmed(self):
        reading = ReadingPace()
        reading.move_to("a", now=0)
        for i in range(6):
            reading.hear(0.1 * i, at=i)
        pace = reading.pace
        self.assertFalse(reading.hear(0.1, at=6))   # one point far behind: not yet
        self.assertAlmostEqual(reading.projected(6), 0.6)
        self.assertTrue(reading.hear(0.15, at=6.5))  # moving on from there: a repeated line
        self.assertEqual(reading.fraction, 0.15)
        self.assertEqual(reading.pace, pace)

    def test_unrecognised_word_does_not_stop_the_highlight(self):
        # The tracker keeps reporting the last word it knew while the singers
        # go on. The highlight must keep moving, never snap back to that word.
        reading = ReadingPace()
        reading.move_to("a", now=0)
        for i in range(5):
            reading.hear(0.1 * i, at=i)              # pace 0.1/s, last new word 0.4 at 4 s
        for t in (4.5, 5, 6, 7, 8):
            self.assertFalse(reading.hear(0.4, at=t))  # same word again, and again
        self.assertAlmostEqual(reading.projected(8), 0.8)
        self.assertTrue(reading.hear(0.85, at=8.5))  # a new word ahead is followed
        self.assertAlmostEqual(reading.fraction, 0.85)

    def test_waits_when_running_ahead_of_the_singers(self):
        reading = ReadingPace()
        reading.move_to("a", now=0)
        for i in range(5):
            reading.hear(0.1 * i, at=i)              # 0.4 at 4 s
        self.assertTrue(reading.hear(0.52, at=6))   # highlight shows 0.6, singers at 0.52
        self.assertAlmostEqual(reading.projected(6.5), 0.6)  # holds, never goes back
        self.assertGreater(reading.projected(9), 0.6)        # then goes on
        self.assertFalse(reading.hear(0.45, at=9.5))         # an older word is ignored

    def test_end_of_passage_timing(self):
        reading = ReadingPace()
        reading.move_to("a", now=0)
        for i in range(5):
            reading.hear(0.2 * i, at=i)              # 0.8 at 4 s, pace 0.2/s
        self.assertEqual(reading.finished_for(4.5), 0)
        self.assertAlmostEqual(reading.finished_for(6.5), 1.5)
        reading.pause(now=6.5)
        self.assertEqual(reading.finished_for(9), 0)  # silence does not count

    def test_pause_and_stale_audio(self):
        reading = ReadingPace()
        reading.move_to("a", now=0)
        reading.hear(0.3, at=1)
        revision = reading.revision
        reading.pause(now=1.5)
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
        self.assertAlmostEqual(reading.projected(30), 1.0)  # on to the end, never past it
        reading.hear(1.0, at=31)                 # a located point refills the allowance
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


class PacedFallbackTest(unittest.TestCase):
    """Auto moves on at the singers' pace when words go unrecognised."""

    def setUp(self):
        self.recital = paath.Recital(Path(tempfile.mkdtemp()) / "position.json")
        self.suggest = self.recital.suggest
        self.suggest.active = self.suggest.auto = True
        self.log = open(Path(tempfile.mkdtemp()) / "log.jsonl", "a", encoding="utf-8")
        self.addCleanup(self.log.close)

    def at(self, step_id):
        with self.recital.lock:
            self.recital.set_position(self.recital.indices[step_id])

    def current(self):
        return self.recital.steps[self.recital.index]["id"]

    def sing_past_the_end(self, tracking=None):
        """Learn a pace, let the highlight reach the end, then keep singing."""
        with self.recital.lock:
            reading = self.suggest.reading
            now = time.monotonic()
            reading.pace = 0.1
            reading.fraction, reading.at, reading.used, reading.paused = 1.0, now - 2.0, 0.0, False
            revision = self.suggest.revision
        window = SimpleNamespace(start=now - 4, end=now)
        self.suggest.finish(threading.Event(), revision, window, 0.2, None, 0.1, self.log, "s", now - 10,
                            "listening", None, None, tracking)

    def test_moves_one_chaupai_after_the_highlight_ends(self):
        self.at("baal-p0034-03")
        self.sing_past_the_end()
        self.assertEqual(self.current(), "baal-p0034-04")
        self.assertGreater(self.suggest.reading.fraction, 0)  # highlight starts where the singers are

    def test_never_more_than_two_moves_without_a_word(self):
        start = self.recital.indices["baal-p0034-03"] - 2
        ids = [s["id"] for s in self.recital.steps[start:start + 5]]
        forms = [self.recital.steps[self.recital.indices[i]]["form"] for i in ids]
        self.assertEqual(forms[:4], ["चौपाई"] * 4)
        self.at(ids[0])
        for _ in range(4):
            self.sing_past_the_end()
        self.assertEqual(self.current(), ids[live_suggest.MAX_PACED_MOVES])
        # A recognised word allows the fallback again.
        heard = SimpleNamespace(progress=100, progress_at=time.monotonic())
        with self.recital.lock:
            self.suggest.note_reading("listening", heard)
        self.sing_past_the_end()
        self.assertEqual(self.current(), ids[live_suggest.MAX_PACED_MOVES + 1])

    def test_moves_into_a_doha_but_never_out_of_one_on_pace(self):
        self.at("baal-p0034-05")          # the next passage is a दोहा, sung straight after
        self.sing_past_the_end()
        self.assertEqual(self.current(), "baal-p0035-01")
        self.at("baal-p0035-01")          # a दोहा: lines not in the book follow it
        self.sing_past_the_end()
        self.sing_past_the_end()
        self.assertEqual(self.current(), "baal-p0035-01")

    def test_fallback_switch_off_means_no_paced_moves(self):
        self.suggest.timed_fallback = False
        self.at("baal-p0034-03")
        self.sing_past_the_end()
        self.assertEqual(self.current(), "baal-p0034-03")

    def test_no_move_during_silence_or_refrain(self):
        self.at("baal-p0034-03")
        with self.recital.lock:
            reading = self.suggest.reading
            now = time.monotonic()
            reading.pace, reading.fraction, reading.at = 0.1, 1.0, now - 3
            revision = self.suggest.revision
        for status in ("quiet", "refrain"):
            self.suggest.finish(threading.Event(), revision, SimpleNamespace(start=now - 4, end=now), 0.2, None,
                                0.1, self.log, "s", now - 10, status, None, None, None)
            self.assertEqual(self.current(), "baal-p0034-03")


if __name__ == "__main__":
    unittest.main()
