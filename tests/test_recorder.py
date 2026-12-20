"""No audio hardware and no live Paath state. Feed deterministic samples into the actual recorder."""
import json
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
import numpy as np

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/"recorder"))
from server import Studio,serve
from capture import RATE,Track
from background import LEVELS, blocks, digest, load


class Synthetic:
    drop=False
    def devices(self,refresh=False):
        return [dict(id=0,name="Microphone (USB2.0 Device)"),dict(id=1,name="Microphone Array (Test laptop)")]
    def connect(self,stack,devices,push):
        done=threading.Event()
        def feed():
            origin=time.monotonic()
            n=0
            while not done.wait(.04):
                for k in devices:
                    samples=np.arange(1920)+1920*n
                    pcm=np.sin(2*np.pi*(330 if k=="k9" else 660)*samples/RATE)*3500
                    pcm[samples%9600==4800]=25000
                    push(k,origin+n*.04,pcm.astype("<i2").tobytes(),False)
                n+=1
        t=threading.Thread(target=feed,daemon=True)
        t.start()
        stack.callback(t.join,1)
        stack.callback(done.set)
        return lambda:not self.drop


class RecorderTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"Guided recordings"
        self.hw=Synthetic()
        self.s=Studio(self.root,self.hw)
        self.addCleanup(self.s.finish)
        self.start=dict(op="record",plan="group",k9=0,room=1)
    def test_preflight(self):
        self.s.command(dict(self.start,op="test"))
        time.sleep(.1)
        self.assertGreater(self.s.state()["meters"]["room"]["peak"],0)
        self.s.command({"op":"stop"})
        self.assertFalse(self.root.exists())
        with self.assertRaises(ValueError):
            self.s.command(dict(self.start,room=0))
        with self.assertRaises(ValueError):
            self.s.command(dict(self.start,room=None,k9=None))
    def test_pair_and_notes(self):
        key=self.s.command(self.start)["id"]
        self.s.command(dict(op="mark",id=key,index=2))
        self.s.command(dict(op="save",id=key,notes={"comments":"राम twice"}))
        time.sleep(.42)
        result=self.s.command(dict(op="stop"))
        item=result["takes"][0]
        self.assertEqual(item["status"],"draft")
        self.assertEqual(item["notes"]["comments"],"राम twice")
        self.assertEqual(item["marks"][0]["card"],2)
        self.assertEqual(len([c for c in item["plan"]["cards"] if c["form"]=="दोहा"]),3)
        tracks=[]
        for k in ("k9","room"):
            with wave.open(str(self.root/key/(k+".wav"))) as f:
                self.assertEqual((f.getframerate(),f.getnchannels(),f.getsampwidth()),(48000,1,2))
                tracks.append(np.frombuffer(f.readframes(f.getnframes()),"<i2"))
        self.assertEqual(len(tracks[0]),len(tracks[1]))
        self.assertGreater(len(tracks[0]),12000)
        self.assertFalse(np.array_equal(*tracks))
        self.assertTrue(np.array_equal(*(np.flatnonzero(x==25000) for x in tracks)))
        self.s.command(dict(op="submit",id=key,notes=item["notes"]))
        opened=Studio(self.root,self.hw).listing()
        self.assertEqual(opened[0]["status"],"submitted")
        self.assertEqual(opened[0]["notes"],item["notes"])
        with self.assertRaises(ValueError):
            self.s.read("../position-v3.0")
    def test_paired_background(self):
        key=self.s.command(self.start)["id"]
        time.sleep(.45)
        self.s.command(dict(op="stop"))
        folder=self.root/key
        hashes={k:digest(folder/(k+".wav")) for k in ("room","k9")}
        with self.assertRaises(ValueError):
            self.s.command(dict(op="mix",id=key))
        self.s.command(dict(op="submit",id=key,notes={"sound":"Room noise only"}))
        self.s.command(dict(op="mix",id=key))
        destination=folder/"simulated"
        meta=json.loads((destination/"mix.json").read_bytes())
        self.assertEqual(meta["split"],"stress")
        self.assertEqual(meta["parent"],key)
        self.assertEqual(len(list(destination.glob("*.wav"))),6)
        noise=[]
        for k,sha in hashes.items():
            track=meta["tracks"][k]
            path=folder/(k+".wav")
            self.assertEqual(digest(path),sha)
            x=np.concatenate(list(blocks(path)))
            for level,db in LEVELS.items():
                f=track["files"][level]
                y=load(destination/f["file"])
                self.assertEqual(len(x),len(y))
                self.assertLessEqual(max(abs(y)),31001)
                residue=y/track["common_gain"]-x
                actual=10*np.log10(np.mean(x*x)/np.mean(residue*residue))
                self.assertAlmostEqual(actual,db,delta=.05)
                if level=="medium":
                    noise.append(residue)
        self.assertGreater(np.corrcoef(*noise)[0,1],.999)
        self.assertTrue(self.s.command(dict(op="mix",id=key))["mixes"])
        saved=Studio(self.root,self.hw).listing()
        self.assertEqual(len(saved),1)
        self.assertTrue(saved[0]["mixes"])
        self.assertEqual(saved[0]["notes"]["sound"],"Room noise only")

    def test_unplug(self):
        self.s.command(dict(self.start,k9=None))
        self.hw.drop=True
        time.sleep(.16)
        r=self.s.command(dict(op="list"))
        self.assertEqual(r["mode"],"idle")
        self.assertIn("interrupted",r["message"])
        self.assertEqual(list(r["takes"][0]["devices"]),["room"])
    def test_no_browser(self):
        self.s.command(self.start)
        self.s.heartbeat-=100
        self.assertEqual(self.s.command(dict(op="poll"))["mode"],"idle")
    def test_late_source(self):
        with tempfile.TemporaryFile() as stream:
            track=Track(stream)
            track.add(.1,(np.ones(1920,dtype="<i2")*999).tobytes(),False)
            track.finish(8000)
            stream.seek(44)
            x=np.frombuffer(stream.read(),"<i2")
            self.assertEqual(len(x),8000)
            self.assertTrue((x[:4800]==0).all() and (x[4800:6720]==999).all() and (x[6720:]==0).all())


if __name__=="__main__":
    if "--browser" in sys.argv:
        # Give the UI a temporary shelf; the node harness tells us when to close.
        from server import ThreadingHTTPServer,Handler
        with tempfile.TemporaryDirectory() as folder, ThreadingHTTPServer(("127.0.0.1",0),Handler) as http:
            http.studio=Studio(Path(folder)/"takes",Synthetic())
            threading.Thread(target=http.serve_forever,daemon=True).start()
            print(http.server_port,flush=True)
            input()
            http.studio.finish()
            http.shutdown()
    else:
        unittest.main()

