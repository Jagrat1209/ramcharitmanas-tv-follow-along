"""Local dual capture. Each input has its own callback, sharing the performance clock."""
import math
import queue
import struct
import threading
import time
from contextlib import ExitStack
from pathlib import Path

import numpy as np

RATE = 48000
MAX_SECONDS = 60*60


def header(frames):
    return struct.pack("<4sI4s4sIHHIIHH4sI",b"RIFF",36+frames*2,b"WAVE",b"fmt ",16,
                       1,1,RATE,RATE*2,2,16,b"data",frames*2)


def seal(file, frames):
    file.truncate(44 + frames*2)
    file.seek(0)
    file.write(header(frames))
    file.seek(0,2)
    file.flush()


class Track:
    """Write mono WAV on a shared timeline. Correct sustained clock drift, not every callback jitter."""
    def __init__(self, output):
        self.file = output
        self.frames = self.gaps = self.overruns = self.adjusted = self.received = 0
        self.max_peak = self.level = self.bias = 0
        self.clipped = 0
        self.last = self.last_header = 0
        if output:
            output.write(header(0))

    def silence(self, frames):
        if self.file and frames>0:
            while frames:
                count = min(frames,RATE)
                self.file.write(bytes(2*count))
                frames -= count
                self.frames += count

    def add(self, start, data, overflow):
        # start is relative to the common record command after both devices opened.
        x = np.frombuffer(data, dtype="<i2")
        pos = round(start*RATE)
        if pos < 0:
            x = x[-pos:]
            pos = 0
        if not len(x):
            return
        self.last = time.monotonic()
        peak = max(abs(int(x.min())),abs(int(x.max())))
        self.level = max(peak,self.level*.78)
        self.max_peak = max(peak,self.max_peak)
        self.clipped += int(peak>=32760)
        self.received += len(x)
        self.overruns += int(overflow)
        if not self.file:
            return
        delta = pos-self.frames
        if self.frames == 0 or abs(delta)>RATE*.06 or overflow:
            if self.frames and abs(delta)>RATE*.06:
                self.gaps += 1
            self.silence(max(0,delta))
            if delta<0:
                x=x[-delta:]
            self.bias=0
        else:
            self.bias = .98*self.bias + .02*delta
            if abs(self.bias)>RATE*.004 and len(x)>1:
                # Gently retime over the whole block rather than cutting a syllable.
                shift = 1 if self.bias>0 else -1
                x = np.interp(np.linspace(0,len(x)-1,len(x)+shift),np.arange(len(x)),x).astype("<i2")
                self.adjusted += shift
        self.file.write(x.tobytes())
        self.frames += len(x)
        if self.frames-self.last_header>=RATE:
            seal(self.file,self.frames)
            self.last_header=self.frames

    def finish(self, frames):
        if self.file:
            self.silence(frames-self.frames)
            seal(self.file,frames)
        return dict(peak=self.max_peak, clipped_blocks=self.clipped, gaps=self.gaps,
                    stream_warnings=self.overruns, timing_adjustment_frames=self.adjusted,
                    captured_frames=self.received)


class Hardware:
    def devices(self, refresh=False):
        # Same COM setup as the main app, without constructing a recital.
        from live_suggest import input_devices
        return [d for d in input_devices(refresh) if d["host"]=="Windows WASAPI"]

    def connect(self, stack, devices, push):
        from live_suggest import windows_audio_thread, sounddevice
        stack.enter_context(windows_audio_thread())
        audio = sounddevice()
        streams=[]
        for key,d in devices.items():
            info=audio.query_devices(d["id"],"input")
            if info["name"]!=d["name"] or audio.query_hostapis(info["hostapi"])["name"]!="Windows WASAPI":
                raise ValueError("Input list changed. Refresh the inputs and try again.")
            def callback(data,frames,timing,status,source=key):
                now=time.monotonic()
                age=timing.currentTime-timing.inputBufferAdcTime
                if not math.isfinite(age) or not 0<age<1:
                    age=frames/RATE
                push(source,now-age,bytes(data),bool(status))
            stream=audio.RawInputStream(device=d["id"],channels=1,dtype="int16",
                                        samplerate=RATE,blocksize=1920,callback=callback)
            stack.callback(stream.close)
            streams.append(stream)
        for stream in streams:
            stream.start()
        return lambda: all(s.active for s in streams)


class Capture:
    def __init__(self, hardware, devices, folder=None):
        self.hardware=hardware
        self.devices=devices
        self.folder=folder
        self.packets=queue.Queue(maxsize=400)
        self.tracks={}
        self.error=""
        self.started=self.stopped=None
        self.result={}
        self.duration=0
        self.halt=threading.Event()
        self.ready=threading.Event()
        self.thread=threading.Thread(target=self.run,daemon=True)
        self.thread.start()

    def stop(self):
        self.stopped=time.monotonic()
        self.halt.set()
        self.thread.join(8)
        if self.thread.is_alive():
            raise ValueError("Still closing the microphones. Try Stop again in a moment.")

    def push(self,source,stamp,pcm,status):
        if self.halt.is_set():
            return
        try:
            self.packets.put_nowait((source,stamp,pcm,status))
        except queue.Full:
            self.error="Recording stopped because the disk could not keep up."
            self.halt.set()

    def consume(self,packet):
        source,stamp,pcm,status=packet
        self.tracks[source].add(stamp-self.started,pcm,status)

    def view(self):
        now=time.monotonic()
        return dict(seconds=round((now-self.started) if self.started and self.thread.is_alive() else self.duration,2),
                    meters={key:dict(peak=round(t.level/32768,4) if now-t.last<.4 else 0,
                                     clipped=t.clipped,warnings=t.gaps+t.overruns)
                            for key,t in self.tracks.items()})

    def run(self):
        try:
            with ExitStack() as files:
                for key in self.devices:
                    output=files.enter_context((Path(self.folder)/(key+".wav")).open("xb")) if self.folder else None
                    self.tracks[key]=Track(output)
                try:
                    with ExitStack() as stack:
                        healthy=self.hardware.connect(stack,self.devices,self.push)
                        self.started=time.monotonic()
                        timeout=MAX_SECONDS if self.folder else 120
                        while not self.halt.is_set():
                            try:
                                self.consume(self.packets.get(timeout=.1))
                            except queue.Empty:
                                pass
                            now=time.monotonic()
                            if all(t.last for t in self.tracks.values()):
                                self.ready.set()
                            if not healthy() or any(now-(t.last or self.started)>2 for t in self.tracks.values()):
                                raise ValueError("Audio interrupted. Check the USB receiver and refresh inputs.")
                            if now-self.started>=timeout:
                                self.error="One-hour limit reached. Start another take." if self.folder else "Mic test ended after two minutes."
                                break
                finally:
                    self.halt.set()
                    if self.started:
                        while not self.packets.empty():
                            self.consume(self.packets.get_nowait())
                    frames=min(RATE*MAX_SECONDS,max((t.frames for t in self.tracks.values()),default=0))
                    if self.stopped and self.started:
                        frames=min(frames,round(max(0,self.stopped-self.started)*RATE))
                    self.duration=frames/RATE
                    for key,t in self.tracks.items():
                        self.result[key]=t.finish(frames)
        except Exception as exc:
            self.error=f"Check the selected mics and Windows microphone access. {exc}"
        finally:
            self.ready.set()

