"""Time the same group clip through the installed Hindi whisper.cpp adapter."""
import json
import socket
import subprocess
import time
from datetime import datetime

from check_group import HERE, ROOT, GroupExcerpt, replay
from audio_input import AudioError, WhisperCpp

if __name__ == "__main__":
    home = ROOT / "audio-tools"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    engine = WhisperCpp(port)
    log = HERE / ("whisper-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".jsonl")
    print(log, flush=True)
    cmd = [str(home / "whisper/Release/whisper-server.exe"), "--host", "127.0.0.1",
           "--port", str(port), "-m", str(home / "ggml-base-q5_1.bin"), "-l", "hi",
           "--threads", "4", "--audio-ctx", "256", "--no-fallback", "--no-gpu"]
    worker = subprocess.Popen(cmd, cwd=home / "whisper/Release", stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for attempt in range(30):
            if worker.poll() is not None:
                raise RuntimeError("Test whisper-server exited during startup.")
            try:
                engine.check()
                break
            except AudioError:
                time.sleep(0.3)
        else:
            raise RuntimeError("Local whisper-server was not ready.")
        result = replay(HERE / "group.wav", HERE / "group.marks.json", log, GroupExcerpt(),
                        engine, "tuning", model="whisper.cpp Base q5_1 Hindi")
        print(json.dumps(result, indent=2))
    finally:
        if worker.poll() is None:
            worker.terminate()
        worker.wait(timeout=10)
