import io
import json
import queue
import tempfile
import threading
import time
import unittest
from array import array
from copy import deepcopy
from http.client import HTTPConnection
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener
from unittest.mock import patch
from zipfile import ZipFile

from audio_input import AudioWindow
from audio_sync import CHAUPAI_END_DELAY, FIRST_ID, LAST_ID, Match, Matcher, passage_words, words
from paath import HOST, INK_PATH, ROOT, PaathHandler, PaathServer, Recital
from phone_access import PhonePairing
from replay import FixtureClock, FixtureRecognizer, ReplayTrial, make_fixture, replay


STEPS = sorted(json.loads((ROOT / "passages.json").read_text(encoding="utf-8"))["passages"],
               key=lambda step: step["order"])
DOHA_10B = "baal-doha-10b"


class MatcherTests(unittest.TestCase):
    def test_opening_and_spelling(self):
        matcher = Matcher(STEPS)
        self.assertEqual((matcher.ids[0], matcher.ids[148]), (FIRST_ID, LAST_ID))
        current, target = matcher.ids[15:17]
        first = list(passage_words(matcher.steps[target])[:6])
        first[1] = first[1][:-1] + "ु"
        match = matcher.suggest(current, " ".join(first))
        self.assertEqual(match.passage_id, target)
        self.assertEqual(match.delay, 0)
        self.assertIsNone(matcher.suggest(current, " ".join(passage_words(matcher.steps[current])[:-1])))
        self.assertIsNone(matcher.suggest(current, ""))
        self.assertIsNone(matcher.suggest(LAST_ID, "राम राम राम"))
        self.assertEqual(words("गाँव १० (x)"), ("गांव",))
        self.assertNotIn("ख", passage_words(matcher.steps[DOHA_10B]))
        for s in STEPS[85:149]:
            with self.subTest(passage=s["id"]):
                self.assertEqual(len(s["lines"]), round(sum(f["height"] for f in s["fragments"])/56))
                self.assertTrue(passage_words(s))

    def test_shared_phrase_and_missing_text_hold(self):
        steps = deepcopy(STEPS[:150])
        current, target = [step["id"] for step in steps[15:17]]
        steps[15]["lines"] = steps[16]["lines"]
        shared = " ".join(passage_words(steps[16])[:6])
        self.assertIsNone(Matcher(steps).suggest(current, shared))
        steps[16].pop("lines")
        self.assertIsNone(Matcher(steps).suggest(current, shared))
        self.assertEqual(Matcher(steps).availability(target), "missing_text")

    def test_only_distinct_complete_chaupai_endings_predict_a_change(self):
        steps = deepcopy(STEPS[:150])
        matcher = Matcher(steps)
        for i in (14, 15, 17):
            current = matcher.ids[i]
            words_at_end = matcher.verses[i][-4:]
            match = matcher.suggest(current, " ".join(words_at_end))
            self.assertEqual((match.passage_id, match.cue), (matcher.ids[i+1], "chaupai_end"))
            self.assertEqual(match.delay, CHAUPAI_END_DELAY)
            self.assertIsNone(matcher.suggest(current, " ".join(words_at_end[-2:])))
        self.assertIsNone(matcher.suggest("baal-doha-01", " ".join(matcher.verses[18])))
        shared = " ".join(matcher.verses[15][-4:])
        steps[14]["lines"] = [shared]
        self.assertIsNone(Matcher(steps).suggest(matcher.ids[15], shared))

    def test_only_adjacent_chaupai_and_doha_are_tracked(self):
        matcher = Matcher(STEPS)
        self.assertEqual(sum(matcher.enabled[:149]), 129)
        opening = "baal-chaupai-p019-01"
        self.assertEqual(matcher.availability("baal-invocation-01"), "manual_form")
        self.assertEqual(matcher.availability("baal-soratha-05"), "manual_form")
        self.assertIsNone(matcher.suggest("baal-soratha-05", " ".join(passage_words(matcher.steps[opening])[:6])))
        self.assertEqual(matcher.availability(opening), "ready")
        self.assertEqual(matcher.availability("baal-chaupai-p031-03"), "manual_next")
        self.assertEqual(matcher.availability("baal-chhand-01"), "manual_form")
        heard = " ".join(passage_words(matcher.steps[DOHA_10B])[:6])
        self.assertIsNone(matcher.suggest("baal-chaupai-p031-03", heard))
        self.assertIsNone(matcher.suggest("baal-chhand-01", heard))
        self.assertEqual(matcher.suggest("baal-doha-10a", heard).passage_id, DOHA_10B)
        self.assertEqual(matcher.availability("baal-p0036-04"), "manual_next")
        self.assertEqual(matcher.availability("baal-p0036-05"), "manual_form")
        self.assertEqual(matcher.availability("baal-p0042-04"), "ready")
        self.assertEqual(matcher.availability(LAST_ID), "ready")

    def test_book_text_and_a_gap_in_verified_text(self):
        matcher = Matcher(STEPS)
        self.assertEqual(matcher.ids, [step["id"] for step in STEPS])
        self.assertEqual(len(matcher.ranges()), 7)
        self.assertTrue(all(matcher.verses))
        for step in STEPS[149:]:
            self.assertEqual(len(step["lines"]), sum(round(f["height"]/56) for f in step["fragments"]),
                             step["id"])
        self.assertEqual(matcher.availability("uttar-p1046-03"), "manual_next")
        start, target = matcher.ids[148:150]
        opening = " ".join(matcher.verses[149][:6])
        self.assertEqual(matcher.suggest(start, opening).passage_id, target)
        steps = list(STEPS)
        steps[149] = {k: v for k, v in steps[149].items() if k != "lines"}
        with_gap = Matcher(steps)
        self.assertEqual(with_gap.availability(start), "end")
        self.assertEqual(with_gap.availability(target), "outside")
        self.assertIsNone(with_gap.suggest(start, " ".join(matcher.verses[150][:6])))

    def test_post_doha_refrain_holds_until_next_passage_words(self):
        matcher = Matcher(STEPS)
        doha = "baal-doha-01"
        for refrain in ("मंगल भवन अमंगल हारी", "दीन दयाल बिरिदु संभारी", "بوانی منگل حاری"):
            self.assertEqual(matcher.assess(doha, refrain), (None, True))
            self.assertEqual(matcher.assess("baal-chaupai-p020-01", refrain), (None, False))
            next_id = "baal-chaupai-p020-03"
            next_words = " ".join(passage_words(matcher.steps[next_id])[:6])
            proposed, holding = matcher.assess(doha, refrain + " " + next_words)
            self.assertFalse(holding)
            self.assertEqual(proposed.passage_id, next_id)


class ReplayTests(unittest.TestCase):
    def test_delayed_ending_uses_publication_time_and_counts_early_moves(self):
        matcher = Matcher(STEPS)
        anchor, target = matcher.ids[14:16]
        ending = matcher.suggest(anchor, " ".join(matcher.verses[14][-4:]))
        marks = [{"at_s": 0, "passage_id": anchor}, {"at_s": 4, "passage_id": target}]
        window = AudioWindow(b"", 16000, 1, 3.75)
        for at, correct in [(3.95, False), (4.15, True)]:
            trial = ReplayTrial(marks, [], matcher)
            output = io.StringIO()
            trial.observe(ending, at, window, 0.1, output)
            event = json.loads(output.getvalue())
            self.assertEqual(event["correct"], correct)
            self.assertEqual(event["cue"], "chaupai_end")
            self.assertEqual(trial.false, int(not correct))

    def test_fixture_and_bound_recording(self):
        matcher = Matcher(STEPS)
        with tempfile.TemporaryDirectory() as temporary:
            wav, marks, log, phrases = make_fixture(Path(temporary), matcher)
            clock = FixtureClock()
            recognizer = FixtureRecognizer(phrases, clock)
            report = replay(wav, marks, log, matcher, recognizer, "fixture", clock.now, clock.sleep)
            self.assertEqual(report["within_2s"], 4)
            self.assertEqual(report["false_advances"], 0)
            self.assertEqual(report["benchmark"], "fixture only")
            with wav.open("ab") as file:
                file.write(b"changed")
            with self.assertRaisesRegex(ValueError, "different recording"):
                replay(wav, marks, log, matcher, recognizer, "fixture", clock.now, clock.sleep)

    def test_late_missed_and_false_counts(self):
        matcher = Matcher(STEPS)
        marks = [{"passage_id": pid, "at_s": i * 4} for i, pid in enumerate(matcher.ids[15:18])]
        interval = {"start_s": 1, "end_s": 2, "kind": "pause"}
        trial = ReplayTrial(marks, [interval], matcher)
        window = AudioWindow(b"", 16000, 1, 1)
        proposal = Match(marks[0]["passage_id"], marks[1]["passage_id"], 1, 0, 4)
        output = io.StringIO()
        trial.observe(proposal, 1.5, window, 0.1, output)
        trial.observe(None, 3, window, 0.1, output)
        trial.observe(proposal, 6.2, AudioWindow(b"", 16000, 1, 6.1), 0.1, output)
        report = trial.report("evaluation", [0.1, 0.1])
        self.assertEqual((report["within_2s"], report["late"], report["never_proposed_in_transition"]), (0, 1, 1))
        self.assertEqual(report["false_during"]["pause"], 1)
        self.assertEqual(report["benchmark"], "no-go")

    def test_inference_crossing_a_mark_is_not_evidence_of_a_transition(self):
        matcher = Matcher(STEPS)
        marks = [{"passage_id": pid, "at_s": i * 4} for i, pid in enumerate(matcher.ids[15:17])]
        trial = ReplayTrial(marks, [{"kind": "repeat", "start_s": 3, "end_s": 4}], matcher)
        proposal = Match(marks[0]["passage_id"], marks[1]["passage_id"], 1, 0, 4)
        trial.observe(proposal, 4.3, AudioWindow(b"", 16000, 1, 3.8), 0.5, io.StringIO())
        report = trial.report("tuning", [0.5])
        self.assertEqual(report["within_2s"], 0)
        self.assertEqual(report["false_during"]["repeat"], 1)

    def test_mixed_clip_scores_only_audio_transitions(self):
        matcher = Matcher(STEPS)
        end = matcher.indices[DOHA_10B] + 1
        marks = [{"passage_id": pid, "at_s": 3 * i} for i, pid in enumerate(matcher.ids[end-4:end])]
        trial = ReplayTrial(marks, [], matcher)
        output = io.StringIO()
        trial.catch_up(3, output)
        self.assertEqual(trial.current, "baal-chhand-01")
        trial.catch_up(6, output)
        self.assertEqual(trial.current, "baal-doha-10a")
        trial.catch_up(10, output)
        match = Match("baal-doha-10a", DOHA_10B, 1, 0, 4)
        trial.observe(match, 10, AudioWindow(b"", 16000, 1, 10), 0.1, output)
        report = trial.report("fixture", [0.1])
        self.assertEqual((report["manual_only_transitions"], report["transitions"], report["within_2s"]), (2, 1, 1))
        self.assertEqual(report["missed_2s"], 0)
        self.assertEqual([json.loads(line)["event"] for line in output.getvalue().splitlines()],
                         ["manual_only_transition", "manual_only_transition", "proposal"])

    def test_single_mark_replays_a_refrain_hold(self):
        matcher = Matcher(STEPS)
        with tempfile.TemporaryDirectory() as temporary:
            wav, marks, log, _ = make_fixture(Path(temporary), matcher)
            data = json.loads(marks.read_text(encoding="utf-8"))
            data["marks"] = [{"at_s": 3, "passage_id": "baal-doha-01"}]
            data["intervals"] = [{"kind": "refrain", "start_s": 3, "end_s": 17}]
            marks.write_text(json.dumps(data), encoding="utf-8")
            clock = FixtureClock()
            tokens = "मंगल भवन अमंगल हारी द्रवउ सो दसरथ अजिर बिहारी".split()
            spoken = list(zip((3.2 + 0.18 * i for i in range(len(tokens))), tokens))
            report = replay(wav, marks, log, matcher, FixtureRecognizer(spoken, clock),
                            "tuning", clock.now, clock.sleep)
            self.assertEqual(report["benchmark"], "hold check only")
            self.assertIsNone(report["within_2s_percent"])
            self.assertEqual(report["false_during"]["refrain"], 0)
            self.assertAlmostEqual(clock.now(), 14)
            windows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            self.assertTrue(any(window.get("refrain") for window in windows))


class FixtureMicrophone:
    def __init__(self, _device, _canceled):
        self.pcm = (array("h", [1500]) * 8000).tobytes()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def window(self, since):
        rate = 16000
        end = time.monotonic()
        size = max(0, min(len(self.pcm), int((end - since) * rate) * 2))
        return AudioWindow(self.pcm[:size], rate, 1, end)


class HeldRecognizer:
    name = "held recognizer test fixture"

    def __init__(self):
        self.requests = queue.Queue()

    def check(self):
        pass

    def recognize(self, _window):
        reply = queue.Queue()
        self.requests.put(reply)
        return reply.get(timeout=4)


class ManualOverrideTests(unittest.TestCase):
    def test_auto_waits_for_ending_and_discards_it_on_a_jump(self):
        with tempfile.TemporaryDirectory() as scratch:
            recital = Recital(Path(scratch) / "isolated.json", rehearsal=True)
            suggest = recital.suggest
            recognizer = HeldRecognizer()
            suggest.recognizer = recognizer
            suggest.microphone = FixtureMicrophone
            current, target = suggest.matcher.ids[14:16]
            ending = " ".join(suggest.matcher.verses[14][-4:])
            recital.update_suggest({"action": "auto", "device": 0, "revision": suggest.revision})
            try:
                held = recognizer.requests.get(timeout=4)
                waiting = threading.Event()
                wait = suggest.cancel.wait

                def signal_delay(seconds):
                    if seconds == CHAUPAI_END_DELAY:
                        waiting.set()
                    return wait(seconds)

                with patch.object(suggest.cancel, "wait", side_effect=signal_delay):
                    held.put(ending)
                    self.assertTrue(waiting.wait(2))
                    self.assertEqual(recital.read(tv=True)["current"]["id"], current)
                    recital.update({"action": "jump", "step_id": current})
                    fresh = recognizer.requests.get(timeout=4)
                    self.assertEqual(recital.read(tv=True)["current"]["id"], current)
                    self.assertFalse(recital.state_file.exists())
                    started = time.monotonic()
                    fresh.put(ending)
                    next_request = recognizer.requests.get(timeout=4)
                    self.assertGreaterEqual(time.monotonic() - started, CHAUPAI_END_DELAY)
                    self.assertEqual(recital.read(tv=True)["current"]["id"], target)
                    recital.update_suggest({"action": "stop"})
                    next_request.put("")
            finally:
                recital.update_suggest({"action": "stop"})
                suggest.worker.join(5)
            events = [json.loads(line) for line in suggest.log_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([e["cue"] for e in events if e["event"] == "auto_advance"], ["chaupai_end"])

    def test_input_test_reports_signal_without_loading_a_model_or_moving(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "isolated.json"
            recital = Recital(path)
            initial = recital.read(operator=True)
            self.assertFalse(initial["suggest"]["can_start"])
            suggest = recital.suggest
            suggest.microphone = FixtureMicrophone
            recognizer = HeldRecognizer()
            suggest.recognizer = recognizer
            with patch.object(recognizer, "check", side_effect=AssertionError("Input test loaded the model")):
                recital.update_suggest({"action": "test-input", "device": 0, "revision": suggest.revision})
                try:
                    for _ in range(30):
                        result = recital.read(operator=True)
                        if result["suggest"]["status"] == "input_signal":
                            break
                        time.sleep(0.05)
                    self.assertTrue(result["suggest"]["is_input_test"])
                    self.assertEqual(result["suggest"]["status"], "input_signal")
                    self.assertGreater(result["suggest"]["level"], 0)
                    self.assertEqual(result["current"], initial["current"])
                    self.assertFalse(path.exists())
                    self.assertFalse(suggest.log_path.exists())
                finally:
                    recital.update_suggest({"action": "stop"})
                    suggest.worker.join(3)
            self.assertFalse(suggest.worker.is_alive())

    def test_auto_moves_tv_and_saves_once_but_stops_at_closing_shloka(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "isolated.json"
            recital = Recital(path, rehearsal=True)
            suggest = recital.suggest
            old, previous = "uttar-p1046-01", "uttar-p1046-02"
            last = "uttar-p1046-03"
            recital.update({"action": "jump", "step_id": old})
            revision = suggest.revision
            canceled = threading.Event()
            suggest.active = suggest.auto = True
            recital.update({"action": "jump", "step_id": previous})
            now = time.monotonic()
            window = AudioWindow(b"", 16000, 1, now)
            output = io.StringIO()
            stale = Match(old, previous, 5, 0, 4)
            suggest.finish(canceled, revision, window, 600, stale, .12, output, "test", now, "listening")
            self.assertEqual(recital.read(tv=True)["current"]["id"], previous)
            self.assertEqual(output.getvalue(), "")
            match = suggest.matcher.suggest(previous, "कामिहि नारि पिआरि जिमि लोभिहि प्रिय")
            suggest.finish(canceled, suggest.revision, window, 600, match, .12, output, "test", now, "listening")
            self.assertEqual(recital.read(tv=True)["current"]["id"], last)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["step_id"], last)
            self.assertFalse(recital.read(operator=True)["suggest"]["can_start"])
            self.assertEqual([json.loads(line)["event"] for line in output.getvalue().splitlines()],
                             ["proposal", "auto_advance"])
            # This models a delayed Next sent by the phone for the old screen.
            self.assertEqual(recital.update({"action": "next", "from_step_id": previous})["current"]["id"], last)
            following = recital.update({"action": "next"}, operator=True)
            self.assertEqual(following["suggest"]["availability"], "manual_form")
            self.assertFalse(Recital(path).read(operator=True)["suggest"]["active"])

    def test_device_gap_discards_inflight_match_and_preserves_manual_control(self):
        with tempfile.TemporaryDirectory() as scratch:
            recital = Recital(Path(scratch) / "isolated.json", rehearsal=True)
            recognizer = HeldRecognizer()
            gap = threading.Event()

            class FailingInput(FixtureMicrophone):
                def interrupted(self, end):
                    return gap.is_set()

            suggest = recital.suggest
            suggest.recognizer = recognizer
            suggest.microphone = FailingInput
            first = recital.read(operator=True)
            words = " ".join(passage_words(first["next"])[:6])
            recital.update_suggest({"action": "start", "device": 0, "revision": suggest.revision})
            try:
                held = recognizer.requests.get(timeout=4)
                gap.set()
                held.put(words)
                next_input = recognizer.requests.get(timeout=4)
                snapshot = recital.read(operator=True)
                self.assertEqual(snapshot["suggest"]["status"], "interrupted")
                self.assertIsNone(snapshot["suggest"]["proposal"])
                self.assertEqual(snapshot["current"], first["current"])
                self.assertFalse(recital.state_file.exists())
                self.assertIn("input_gap", suggest.log_path.read_text(encoding="utf-8"))
                recital.update_suggest({"action": "stop"})
                next_input.put("")
            finally:
                recital.update_suggest({"action": "stop"})
                suggest.worker.join(5)
            self.assertEqual(recital.update({"action": "next"})["current"]["id"], first["next"]["id"])

    def test_suggest_releases_microphone_at_manual_boundary_and_resumes(self):
        with tempfile.TemporaryDirectory() as scratch:
            recital = Recital(Path(scratch) / "paath-test-position.json")
            recognizer = HeldRecognizer()
            transitions = queue.Queue()

            class TrackingMicrophone(FixtureMicrophone):
                def __enter__(self):
                    transitions.put("opened")
                    return self

                def __exit__(self, *_):
                    transitions.put("closed")

            recital.suggest.recognizer = recognizer
            recital.suggest.microphone = TrackingMicrophone
            opening = recital.update({"action": "jump", "step_id": FIRST_ID}, operator=True)
            self.assertFalse(opening["suggest"]["can_start"])
            with self.assertRaisesRegex(ValueError, "चौपाई"):
                recital.update_suggest({"action": "start", "device": 0, "revision": opening["suggest"]["revision"]})
            before_gap = recital.suggest.matcher.ids[80]
            initial = recital.update({"action": "jump", "step_id": before_gap}, operator=True)
            recital.update_suggest({"action": "start", "device": 0, "revision": initial["suggest"]["revision"]})
            try:
                self.assertEqual(transitions.get(timeout=4), "opened")
                held = recognizer.requests.get(timeout=4)
                boundary = recital.update({"action": "next"}, operator=True)
                self.assertEqual(boundary["suggest"]["status"], "manual_next")
                held.put(" ".join(passage_words(boundary["current"])[:6]))
                self.assertEqual(transitions.get(timeout=4), "closed")
                manual = recital.update({"action": "next"}, operator=True)
                self.assertEqual(manual["current"]["id"], "baal-chhand-01")
                self.assertEqual(manual["suggest"]["status"], "manual_form")
                with self.assertRaises(queue.Empty):
                    recognizer.requests.get(timeout=0.6)
                resumed = recital.update({"action": "next"}, operator=True)
                self.assertEqual(resumed["current"]["id"], "baal-doha-10a")
                self.assertEqual(resumed["suggest"]["status"], "ready")
                self.assertEqual(transitions.get(timeout=4), "opened")
                held = recognizer.requests.get(timeout=4)
                held.put(" ".join(passage_words(recital.suggest.matcher.steps[DOHA_10B])[:6]))
                next_request = recognizer.requests.get(timeout=4)
                self.assertEqual(recital.read(operator=True)["suggest"]["proposal"]["id"], DOHA_10B)
                self.assertEqual(recital.read(tv=True)["current"]["id"], "baal-doha-10a")
                recital.update_suggest({"action": "stop"})
                next_request.put("")
            finally:
                recital.update_suggest({"action": "stop"})
                recital.suggest.worker.join(5)
            self.assertFalse(recital.suggest.worker.is_alive())

    def test_laptop_and_paired_phone_cancel_inflight_results(self):
        with tempfile.TemporaryDirectory() as scratch, ZipFile(INK_PATH) as ink:
            state_file = Path(scratch) / "paath-test-position.json"
            recital = Recital(state_file)
            recognizer = HeldRecognizer()
            recital.suggest.recognizer = recognizer
            recital.suggest.microphone = FixtureMicrophone
            desktop = PaathServer((HOST, 0), PaathHandler)
            phone = PaathServer((HOST, 0), PaathHandler)
            phone.pairing = PhonePairing(HOST, phone.server_port)
            for server in (desktop, phone):
                server.recital = recital
                server.ink = ink
                threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(phone.server_close)
            self.addCleanup(desktop.server_close)
            self.addCleanup(phone.shutdown)
            self.addCleanup(desktop.shutdown)
            opener = build_opener(ProxyHandler({}))
            desktop_url, phone_url = [f"http://{HOST}:{server.server_port}" for server in (desktop, phone)]
            current, following = STEPS[15:17]

            def request(base, path, command=None, headers=None):
                headers = dict(headers or {})
                if command is not None:
                    headers.update({"Content-Type": "application/json", "Origin": base})
                with opener.open(Request(base + path, None if command is None else json.dumps(command).encode(),
                                         headers=headers), timeout=4) as response:
                    return json.load(response)

            def state():
                return request(desktop_url, "/api/state")

            jump = {"action": "jump", "step_id": current["id"]}
            initial = request(desktop_url, "/api/state", jump)
            request(desktop_url, "/api/suggest", {
                "action": "start", "device": 0, "revision": initial["suggest"]["revision"],
            })
            held = recognizer.requests.get(timeout=4)
            request(desktop_url, "/api/state", jump)
            spoken = " ".join(passage_words(following)[:6])
            held.put(spoken)
            new = recognizer.requests.get(timeout=4)
            self.assertIsNone(state()["suggest"]["proposal"])
            new.put(spoken)
            held = recognizer.requests.get(timeout=4)
            self.assertEqual(state()["suggest"]["proposal"]["id"], following["id"])
            tv = request(desktop_url, "/api/tv")
            self.assertNotIn("suggest", tv)
            self.assertEqual(tv["current"]["id"], current["id"])
            fields = urlencode({"key": phone.pairing.form_key, "pin": phone.pairing.pin}).encode()
            # Read the actual redirect and session from the PIN endpoint.
            conn = HTTPConnection(HOST, phone.server_port, timeout=4)
            conn.request("POST", "/api/pair", body=fields, headers={
                "Content-Type": "application/x-www-form-urlencoded",
            })
            pair_response = conn.getresponse()
            self.assertEqual(pair_response.status, 303)
            headers = {"Cookie": pair_response.getheader("Set-Cookie").split(";", 1)[0],
                       "X-Paath-Control-Key": phone.pairing.control_key}
            pair_response.read()
            conn.close()
            for path in ("/listen", "/api/listen", "/listen.wav", "/api/rehearsals",
                         "/api/rehearsals/job", "/api/rehearsals/results", "/api/rehearsals/audio", "/library.js", "/replay"):
                with self.assertRaises(HTTPError) as blocked:
                    request(phone_url, path, headers=headers)
                self.assertEqual(blocked.exception.code, 404)
                blocked.exception.close()
            for path in ("/api/rehearsals", "/api/rehearsals/audio"):
                with self.assertRaises(HTTPError) as blocked:
                    request(phone_url, path, {"action": "cancel"}, headers=headers)
                self.assertEqual(blocked.exception.code, 404)
                blocked.exception.close()
            moved = request(phone_url, "/api/state", {"action": "next"}, headers)
            self.assertEqual(moved["current"]["id"], following["id"])
            self.assertNotIn("suggest", moved)
            request(phone_url, "/api/state", {"action": "previous"}, headers)
            self.assertIsNone(state()["suggest"]["proposal"])
            held.put(spoken)
            new = recognizer.requests.get(timeout=4)
            self.assertIsNone(state()["suggest"]["proposal"])
            request(desktop_url, "/api/suggest", {"action": "stop"})
            new.put("")
            recital.suggest.worker.join(3)
            self.assertFalse(recital.suggest.worker.is_alive())
            with self.assertRaises(HTTPError) as unavailable:
                request(phone_url, "/api/suggest/inputs", headers=headers)
            self.assertEqual(unavailable.exception.code, 404)
            unavailable.exception.close()
            self.assertEqual(Recital(state_file).read()["current"]["id"], current["id"])
            log = [json.loads(line) for line in state_file.with_suffix(".sync.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([entry["passage_id"] for entry in log if entry["event"] == "proposal"], [following["id"]])


if __name__ == "__main__":
    unittest.main()
