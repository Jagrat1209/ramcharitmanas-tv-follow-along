"""Private recording library, session boundaries and generated test signals."""

import io
import json
import math
import tempfile
import threading
import unittest
import wave
from array import array
from pathlib import Path
from unittest.mock import patch

from alignment import CONSONANTS, HindiAlignment, consonants, resumed_opening, voice_onset
from audio_input import AudioError, AudioWindow
from audio_sync import DOHA_REFRAIN, Matcher
from draft_cues import assign_cues
from paath import ROOT, Recital
from alignment_checks import disturbed_take
from rehearsal_player import PracticeInput
from rehearsal_lab import totals
from replay import FixtureClock, ReplayTrial, replay, rehearsal_benchmark

try:
    import numpy as np
except ImportError:
    np = None


STEPS = sorted(json.loads((ROOT / "passages.json").read_text(encoding="utf-8"))["passages"],
               key=lambda step: step["order"])
MATCHER = Matcher(STEPS)
START, NEXT = MATCHER.ids[14:16]


def tone(timing=0, gain=1, rate=16000):
    pcm = array("h")
    for segment in range(100):
        volume = gain * (270 + (segment ** 2 * 87 + timing * segment) % 4057)
        pcm.extend(int(volume * math.sin(k * 0.19)) for k in range(rate // 20))
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(pcm.tobytes())
    return output.getvalue()


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.recital = Recital(self.root / "isolated.json", rehearsal=True)
        self.lab = self.recital.lab
        self.wav = tone()
        self.key = self.lab.add(self.wav)["key"]
        self.data = {"schema": 1, "reader": "Reader A", "split": "tuning", "audio_sha256": self.key,
                     "marks": [{"at_s": 0.4, "passage_id": START}], "intervals": []}

    def save(self):
        return self.lab.save({"key": self.key, "data": self.data})

    def test_checked_paths_and_audio(self):
        for key in ("..", "../audio.wav", None, self.key + "/../", "a"*63):
            with self.assertRaises(ValueError):
                self.lab.audio_path(key)
        for raw in (b"not a WAV", self.wav[:-3], tone(rate=8000)):
            with self.assertRaises(ValueError):
                self.lab.add(raw)
        self.data["audio_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            self.save()
        self.assertFalse(self.lab.library())

    def test_revisions_reopen_and_original_is_intact(self):
        first = self.save()
        self.data["marks"].append({"at_s": 2, "passage_id": NEXT})
        second = self.save()
        self.assertNotEqual(first["revision"], second["revision"])
        self.assertEqual([t["count"] for t in self.lab.library()], [2, 1])
        self.assertEqual(len(self.lab.details(**first)["data"]["marks"]), 1)
        self.assertEqual(self.lab.audio_path(self.key).read_bytes(), self.wav)
        self.assertFalse(self.recital.state_file.exists())
        self.assertEqual(self.lab.add(self.wav)["key"], self.key)
        self.assertEqual(len(self.lab.comparison()["rows"]), 1)
        self.assertEqual(self.lab.comparison()["rows"][0]["revision"], second["revision"])

    def test_split_isolation_including_changed_volume(self):
        self.save()
        self.data.update(split="evaluation", confirmed=True)
        with self.assertRaisesRegex(ValueError, "different set"):
            self.save()
        first_key = self.key
        self.key = self.lab.add(tone(gain=2))["key"]
        self.assertNotEqual(first_key, self.key)
        self.data["audio_sha256"] = self.key
        with self.assertRaisesRegex(ValueError, "other set"):
            self.save()
        self.key = self.lab.add(tone(timing=395))["key"]
        self.data["audio_sha256"] = self.key
        self.data["marks"][0]["source"] = "draft"
        with self.assertRaisesRegex(ValueError, "independently"):
            self.save()
        self.data["marks"][0]["source"] = "manual"
        ref = self.save()
        with self.assertRaises(ValueError):
            self.lab.begin({**ref, "action": "draft"})
        with self.assertRaisesRegex(AudioError, "independent"):
            PracticeInput(None, START, (self.lab.audio_path(self.key), self.lab.revision(**ref)), MATCHER)

    def test_cancel_and_exclusive_job(self):
        entered, release = threading.Event(), threading.Event()
        ref = self.save()

        def blocking_draft(wav, matcher, anchor, at, progress):
            entered.set()
            release.wait(3)
            progress(0.2)

        with patch("rehearsal_lab.draft_cues", blocking_draft):
            job = self.lab.begin({**ref, "action": "draft"})
            self.assertTrue(entered.wait(3))
            with self.assertRaises(ValueError):
                self.lab.begin({**ref, "action": "score"})
            with self.assertRaisesRegex(ValueError, "recording test"):
                self.recital.update_suggest({"action": "practice", "revision": self.recital.suggest.revision})
            self.assertEqual(self.lab.stop("unrelated")["status"], "running")
            self.lab.stop(job["id"])
            release.set()
            self.lab.worker.join(4)
        self.assertEqual(self.lab.status()["status"], "cancelled")
        self.assertFalse(self.recital.state_file.exists())

    def test_replay_does_not_turn_tuning_into_evaluation(self):
        ref = self.save()
        with self.assertRaisesRegex(ValueError, "independent"):
            replay(self.lab.audio_path(self.key), self.lab.revision(**ref), self.root / "log",
                   MATCHER, HindiAlignment(), "evaluation")
        self.assertFalse((self.root / "log").exists())

    def test_reencodes_share_one_comparison_row(self):
        self.save()
        self.key = self.lab.add(tone(gain=2))["key"]
        self.data["audio_sha256"] = self.key
        self.save()
        self.assertEqual(len(self.lab.library()), 2)
        self.assertEqual(len(self.lab.comparison()["rows"]), 1)

    def test_comparison_weights_individual_transitions(self):
        def case(count, delays):
            return {"report": {
                "transitions": count, "within_2s": sum(t <= 2 for t in delays),
                "late": sum(t > 2 for t in delays), "never_proposed_in_transition": count - len(delays),
                "false_advances": 0, "distant_advances": 0,
                "false_during": dict.fromkeys(("pause","repeat","handover","refrain"), 0),
                "marked_intervals": dict.fromkeys(("pause","repeat","handover","refrain"), 0),
            }, "delays": delays}
        scores = totals([case(1, [3]), case(4, [1, 1.5, 1.9]), {}])
        self.assertEqual(scores["within_2s_percent"], 60.0)
        self.assertEqual(scores["delay_s_median"], 1.7)
        self.assertEqual(scores["scored_takes"], 2)
        self.assertEqual(scores["never_proposed_in_transition"], 1)

    def test_benchmark_threshold_and_no_unsafe_advance(self):
        checked = {"pause": 1, "repeat": 1}
        self.assertEqual(rehearsal_benchmark(20, 19, 0, checked), "go")
        self.assertEqual(rehearsal_benchmark(20, 18, 0, checked), "no-go")
        self.assertEqual(rehearsal_benchmark(20, 20, 1, checked), "no-go")
        self.assertIn("incomplete", rehearsal_benchmark(20, 20, 0, {"pause": 1, "repeat": 0}))
        self.assertIn("incomplete", rehearsal_benchmark(0, 0, 0, checked))

    def test_evaluation_coverage_and_revision_replacement(self):
        self.data.update(split="evaluation", confirmed=True)
        self.data["marks"].append({"at_s": 2, "passage_id": NEXT})
        self.data["intervals"] = [{"kind": k, "start_s": a, "end_s": a+0.3}
                                  for k, a in (("pause", 0.8), ("repeat", 1.3))]
        ref = self.save()
        trial = ReplayTrial(self.data["marks"], self.data["intervals"], MATCHER)
        trial.delays[1] = 1.2
        result = {"report": trial.report("evaluation", [0.5]), "finished": "test",
                  "version": self.lab.version, "proposals": [{"correct": True, "delay_s": 1.2}]}
        filename = self.lab.revision(**ref)
        for suffix in ("first", "second"):
            filename.with_name(ref["revision"] + "-" + suffix + ".report.json").write_text(
                json.dumps(result), encoding="utf-8")
        recorded = self.lab.comparison()["groups"]["evaluation"]
        self.assertEqual(recorded["benchmark"], "go")
        self.assertEqual((recorded["covered_pairs"], recorded["eligible_pairs"]), (1, 5692))
        self.assertEqual(recorded["scored_takes"], 1)
        self.assertEqual(recorded["within_2s"], 1)
        self.data["marks"][1]["at_s"] += 0.1
        self.save()
        self.assertIsNone(self.lab.comparison()["groups"]["evaluation"])
        self.assertEqual(len(self.lab.details(**ref)["reports"]), 2)

    def test_draft_and_timed_report_are_separate(self):
        ref = self.save()
        with patch("rehearsal_lab.draft_cues", return_value=self.data["marks"]):
            self.lab.begin({**ref, "action": "draft"})
            self.lab.worker.join(4)
        self.assertEqual(self.lab.status()["result"]["marks"], self.data["marks"])
        self.assertFalse(self.lab.details(**ref)["reports"])

        def report(wav, marks, path, matcher, engine, split, **options):
            options["progress"](0.5)
            path.write_text('{"event":"window"}\n{"event":"proposal","at_s":2.5}\n', encoding="utf-8")
            return {"transitions": 1}

        with patch("rehearsal_lab.replay", report):
            self.lab.begin({**ref, "action": "score"})
            self.lab.worker.join(4)
        result = self.lab.details(**ref)["reports"][0]
        self.assertEqual(result["proposals"], [{"event":"proposal", "at_s":2.5}])
        self.assertEqual(result["report"]["transitions"], 1)
        with patch("rehearsal_lab.replay",side_effect=report) as scored:
            self.lab.begin({**ref,"action":"score","prediction":"sensitive"})
            self.lab.worker.join(4)
            self.assertEqual(scored.call_args.args[4].prediction,"sensitive")
            self.assertIn("sensitive trial", self.lab.status()["result"]["version"])
        with self.assertRaises(ValueError):
            self.lab.begin({**ref,"action":"score","prediction":"unknown"})

    def test_overrun_uses_recent_audio(self):
        anchor = self.save()
        clock = FixtureClock()
        ends = []
        class Slow:
            name = "simulated slow engine"

            def check(self):
                pass

            def recognize(self, window):
                ends.append(window.end)
                clock.sleep(0.73)
                return ""

        replay(self.lab.audio_path(self.key), self.lab.revision(**anchor), self.root/"log",
               MATCHER, Slow(), "fixture", clock.now, clock.sleep)
        self.assertAlmostEqual(ends[1] - ends[0], 0.73, places=4)
        self.assertLessEqual(ends[-1], 5)


@unittest.skipIf(np is None, "Optional NumPy absent")
class AcousticCoverageTests(unittest.TestCase):
    def setUp(self):
        model = self.model = HindiAlignment()
        model.np = np
        model.projection = np.vstack((np.zeros((4, len(CONSONANTS))), np.eye(len(CONSONANTS))))
        model.tokens = {i+4: group[0] for i, group in enumerate(CONSONANTS)}

    def frames(self, text):
        ids = [x for group in consonants(text) for x in (0, group + 4)]
        return np.eye(4 + len(CONSONANTS))[ids] * 20

    def test_ideal_phones_for_opening_and_closing_pairs(self):
        checked = 0
        closing_pair = "uttar-p1046-02"
        for i, anchor in enumerate(MATCHER.ids):
            if i >= 149 and anchor != closing_pair:
                continue
            if MATCHER.availability(anchor) != "ready":
                continue
            checked += 1
            this = "".join(MATCHER.verses[i])
            following = "".join(MATCHER.verses[i + 1])
            proposal, _, _ = self.model.score_frames(MATCHER, anchor, self.frames(following[:20]))
            self.assertIsNotNone(proposal, anchor)
            self.assertEqual(proposal.passage_id, MATCHER.ids[i+1])
            self.assertEqual(proposal.delay, 0)
            tail, _, _ = self.model.score_frames(MATCHER, anchor, self.frames(this[-24:]))
            if MATCHER.steps[anchor]["form"] == "चौपाई":
                self.assertEqual(tail.cue, "chaupai_end", anchor)
                self.assertEqual(tail.passage_id, MATCHER.ids[i+1])
            else:
                self.assertIsNone(tail, anchor)
            for text in (this[:22], this[-10:] + this[:10], "राम राम राम राम राम"):
                self.assertIsNone(self.model.score_frames(MATCHER, anchor, self.frames(text))[0], anchor)
            if MATCHER.steps[anchor]["form"] == "दोहा":
                for refrain in DOHA_REFRAIN:
                    match, hold, _ = self.model.score_frames(MATCHER, anchor, self.frames("".join(refrain)))
                    self.assertIsNone(match)
                    self.assertTrue(hold)
        self.assertEqual(checked, 126)

    def test_optional_refrain_alignment_on_synthetic_peaks(self):
        start = MATCHER.indices["baal-doha-01"]
        following = "".join(MATCHER.verses[start+1])
        doha = "".join(MATCHER.verses[start])
        for insertion in ("", "".join(DOHA_REFRAIN[0]), "".join(DOHA_REFRAIN[1]),
                          "".join(w for words in DOHA_REFRAIN for w in words)):
            groups = consonants(doha + insertion + following)
            obs = [(i * 0.28, np.eye(len(CONSONANTS))[ch]) for i, ch in enumerate(groups)]
            result = assign_cues(np, obs, MATCHER, MATCHER.ids[start], 0.0)
            self.assertEqual(len(result), 2)
            self.assertAlmostEqual(result[1]["at_s"], 0.28 * len(consonants(doha + insertion)), places=2)
            self.assertEqual(result[1]["source"], "draft")

    def test_stream_history_is_discarded_on_a_new_session_or_silence(self):
        engine = self.model
        engine.emissions = lambda window: np.zeros((94, len(CONSONANTS) + 4))
        first = engine.stream()
        window = AudioWindow(bytes(60800), 16000, 1, 1.9)
        first.assess(MATCHER, START, window)
        self.assertIsNotNone(first.previous)
        self.assertIsNone(engine.stream().previous)
        first.assess(MATCHER, START, AudioWindow(b"", 16000, 1, 2))
        self.assertIsNone(first.previous)

    def test_pause_requires_a_distinct_fresh_opening(self):
        def signal(voiced, channels=1, rate=16000):
            pcm = np.full((round(1.9 * rate), channels), 30, dtype="<i2")
            if voiced:
                pcm[-round(voiced*rate):] = 600
            return AudioWindow(pcm.tobytes(), rate, channels, 1.9)

        for duration in (0, 1.9):
            self.assertIsNone(voice_onset(np, signal(duration)))
            self.assertEqual(self.model.onset_delay(signal(duration)), 0)
        self.assertAlmostEqual(self.model.onset_delay(signal(0.6, 2, 48000)), 0.4)
        self.assertEqual(self.model.onset_delay(signal(1.0)), 0)
        text = "".join(MATCHER.verses[15])
        evidence = [np.eye(len(CONSONANTS))[i].tolist() for i in consonants(text)[:4]]
        peaks = np.array([47, 60, 67, 78])
        self.assertGreater(resumed_opening(np, signal(1.0), peaks, evidence, text, ["राम राम"]), 0)
        self.assertEqual(resumed_opening(np, signal(1.0), peaks, evidence, text, [text]), 0)
        self.assertEqual(resumed_opening(np, signal(1.0), peaks, evidence[:3], text, []), 0)
        self.assertEqual(resumed_opening(np, signal(1.0), peaks-45, evidence, text, []), 0)
        self.assertEqual(resumed_opening(np, signal(0), peaks, evidence, text, []), 0)

    def test_inserted_intervals_shift_ground_truth(self):
        pcm = np.arange(6 * 16000, dtype=float) % 5000
        marks = [{"at_s": i*2, "passage_id": s, "phrases_s": [i*2, i*2+1]}
                 for i, s in enumerate(MATCHER.ids[14:17])]
        changed, times, holds = disturbed_take(
            pcm, marks, [{"kind": "refrain", "start_s": 5, "end_s": 6}], np)
        self.assertEqual([mark["at_s"] for mark in times], [0, 4, 7])
        self.assertEqual([(h["kind"], h["start_s"], h["end_s"]) for h in holds],
                         [("pause", 2, 4), ("repeat", 6, 7), ("refrain", 8, 9)])
        self.assertTrue(np.array_equal(changed[5*16000:6*16000], changed[6*16000:7*16000]))
        self.assertFalse(changed[2*16000:4*16000].any())
