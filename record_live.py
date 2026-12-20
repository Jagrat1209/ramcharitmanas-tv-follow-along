"""Save paired training audio and approximate display times for the current live session."""
from datetime import datetime
import json
from pathlib import Path
import shutil
import time
from urllib.request import urlopen

from recorder.capture import Capture, Hardware, RATE

ROOT = Path(__file__).resolve().parent / "test data" / "Live Paath"


def state():
    with urlopen("http://127.0.0.1:8765/api/state", timeout=2) as response:
        return json.load(response)


def record():
    live = state()["suggest"]
    if not live["active"] or live["is_practice"] or live["is_input_test"]:
        raise RuntimeError("Start listening to the live microphones in Paath first.")
    instance = live["instance"]
    ids = live["setup"]["device"]
    if not isinstance(ids,dict):
        raise RuntimeError("Choose the paired USB and room inputs first.")
    hardware = Hardware()
    inputs = {d["id"]: d for d in hardware.devices()}
    devices = {role: inputs[index] for role, index in ids.items()}
    folder = ROOT / datetime.now().strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    (folder / "Stop recording.cmd").write_text('@echo off\ntype nul > "%~dp0STOP"\n')
    last_seen = time.monotonic()
    reason = ""
    for number in range(1, 49):
        part = folder / f"{number:03}"
        part.mkdir()
        cap = Capture(hardware, devices, part)
        try:
            cap.ready.wait(5)
            if cap.started is None:
                raise RuntimeError(cap.error or "No audio")
            stamp = datetime.fromtimestamp(time.time() + cap.started - time.monotonic()).astimezone()
            info = dict(start=stamp.isoformat(), devices=devices, rate=RATE, instance=instance,
                        use="tuning", marks="Displayed positions only. Verify against audio before training.")
            (part / "session.json").write_text(json.dumps(info, indent=2))
            previous = None
            with (part / "display.jsonl").open("w", encoding="utf8", buffering=1) as log:
                while cap.thread.is_alive() and time.monotonic() - cap.started < 3590:
                    if (folder / "STOP").exists():
                        reason = "Stopped by operator"
                        break
                    if shutil.disk_usage(folder).free < 1024**3:
                        reason = "Low space"
                        break
                    try:
                        current = state()
                        s = current["suggest"]
                        if s["instance"] != instance or not s["active"] or s["setup"]["device"] != ids:
                            reason = "Paath session ended"
                            break
                        last_seen = time.monotonic()
                        key = (current["cursor"], s["revision"], s["selected_role"], s["tracking_light"])
                        if key != previous:
                            log.write(json.dumps(dict(seconds=round(last_seen-cap.started,3),
                                passage_id=current["current"]["id"], revision=s["revision"],
                                mic=s["selected_role"], light=s["tracking_light"], auto=s["auto"],
                                status=s["status"], levels=s["input_levels"])) + "\n")
                            previous = key
                    except (OSError, ValueError, KeyError):
                        if time.monotonic() - last_seen > 30:
                            reason = "Paath unavailable"
                            break
                    time.sleep(.35)
        finally:
            cap.stop()
            (part / "result.json").write_text(json.dumps(dict(seconds=cap.duration,
                tracks=cap.result, error=cap.error, reason=reason or "segment ended"), indent=2))
        if reason or cap.error:
            break


if __name__ == "__main__":
    record()
