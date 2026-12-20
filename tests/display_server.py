"""Stdin-driven post-recognition timing fixture for tests/display.cjs."""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from paath import HOST, INK_PATH, PaathServer, PaathHandler, Recital
from phone_access import PhonePairing
from audio_sync import Match
from audio_input import AudioWindow

with tempfile.TemporaryDirectory() as scratch, ZipFile(INK_PATH) as ink, \
        PaathServer((HOST, 0), PaathHandler) as server, PaathServer((HOST, 0), PaathHandler) as phone:
    path = Path(scratch) / "test.json"
    recital = Recital(path, rehearsal=True)
    if "--pickups" in sys.argv:
        # The browser test must never open a real Windows device.
        import paath
        import numpy  # Load before the server waits on a blocking stdin pipe.
        paath.input_devices = lambda refresh=False: [
            dict(id=i,name=name,host="Windows WASAPI")
            for i,name in enumerate(("USB K9", "Microphone Array Intel", "Second USB"))]

        class FakeInput:
            def __init__(self,device,canceled):
                self.device = device

            def __enter__(self):
                return self

            def __exit__(self,*args):
                pass

            def window(self,since):
                return AudioWindow(bytes([0,self.device+1])*16000,16000,1,time.monotonic())

            def interrupted(self,end):
                return False
        recital.suggest.microphone = FakeInput
        # Exercise model selection even when optional weight files are absent.
        recital.suggest.models = ["whisper-base","whisper-small"]
        paath.LocalWhisper.installed = lambda self: True
        def mock_session(engine):
            engine.np = numpy
            engine.prepare_vocabulary(numpy)
            engine.session = object()
        paath.HindiAlignment.check = mock_session
        paath.HindiAlignment.emissions = lambda engine,w: numpy.zeros((79,len(engine.tokens)))
        from replay import make_fixture
        from rehearsal_lab import read_json, write_new
        from recording_marks import sha256
        folder = path.parent/"tones"
        folder.mkdir()
        sound, cues, _, _ = make_fixture(folder,recital.suggest.matcher)
        key = recital.lab.add(sound.read_bytes())["key"]
        data = dict(read_json(cues),split="tuning",audio_sha256=sha256(sound))
        ref = recital.lab.save(dict(key=key,data=data))
        mark_file = recital.lab.revision(**ref)
        for i, version in enumerate(("v2.6.2","v3.1","v3.1 alternating trial")):
            result = dict(version=version,split="tuning",proposals=[],finished=f"2026-01-0{i+1}T00:00:00Z",
                          report=dict(transitions=4,within_2s=0,late=0,never_proposed_in_transition=4,
                                      false_advances=0,marked_intervals={},manual_only_transitions=0,
                                      false_during={},benchmark="tuning only"))
            write_new(mark_file.with_name(ref["revision"]+f"-{i:032d}.report.json"),result)
    measured = []
    if "--practice" in sys.argv:
        def timed_move(match):
            source = recital.suggest.practice
            before = time.time_ns()/1e6
            position = source.position()
            inference = recital.suggest.latency_ms
            if recital.auto_advance(match):
                measured.append(dict(id=match.passage_id, cue=match.cue, at_s=position,
                                     inference_ms=inference,
                                     recognized_ms=before, saved_ms=time.time_ns()/1e6))
                return True
            return False
        recital.suggest.advance = timed_move
    phone.pairing = PhonePairing(HOST, phone.server_port)
    for listener in (server, phone):
        listener.recital, listener.ink = recital, ink
        threading.Thread(target=listener.serve_forever, daemon=True).start()
    print(json.dumps([server.server_port, phone.server_port, phone.pairing.pin]), flush=True)
    with path.with_suffix(".jsonl").open("w", encoding="utf8") as log:
        # Blocking reads from a Windows CRT pipe can stall native model
        # imports. Leave stdin alone until the practice worker has started.
        if "--practice" in sys.argv:
            until = time.monotonic() + 30
            while recital.suggest.practice is None and time.monotonic() < until:
                time.sleep(.05)
        for command in sys.stdin:
            if command.strip() == "stop":
                break
            if command.strip() == "resume":
                print(json.dumps(Recital(path).read()["current"]["id"]), flush=True)
                continue
            if command.strip() == "measured":
                print(json.dumps(measured), flush=True)
                continue
            s = recital.suggest
            if command.strip() in ("estimate","green","lost","manual"):
                action = command.strip()
                if action=="estimate":
                    recital.update(dict(action="jump",step_id=s.matcher.ids[2596]))
                    s.active = s.auto = True
                    s.profile = "balanced"
                    s.recognizer = recital.live_engine(s.profile)
                    tracking = s.recognizer.stream()
                    tracking.timing_id = s.passage_id
                    now = time.monotonic()
                    for pos in (.12,.25,.37,.48):
                        tracking.timing.add(now-17.4+16*pos,pos)
                    window = AudioWindow(bytes(32000),16000,1,now)
                    s.finish(threading.Event(),s.revision,window,0,None,0,log,"test",now,
                             "quiet",tracking=tracking)
                    assert s.passage_id==s.matcher.ids[2597]
                elif action=="green":
                    with recital.lock:
                        s.last_estimate = None
                        s.last_heard = time.monotonic()
                elif action=="lost":
                    with recital.lock:
                        s.status = "interrupted"
                else:
                    with recital.lock:
                        s.stop()
                print(json.dumps(s.passage_id),flush=True)
                continue
            s.active = s.auto = True
            target = recital.steps[recital.index+1]["id"]
            match = Match(s.passage_id, target, 6, 1, None)
            w = AudioWindow(bytes(32000), 16000, 1, time.monotonic())
            start = time.time_ns()/1e6
            s.finish(threading.Event(), s.revision, w, 500, match, 0, log, "test", w.end, "listening")
            assert s.passage_id == target
            print(json.dumps([target, start, time.time_ns()/1e6]), flush=True)
    with recital.lock:
        recital.suggest.stop()
    if recital.suggest.worker:
        recital.suggest.worker.join(5)
    server.shutdown()
    phone.shutdown()

