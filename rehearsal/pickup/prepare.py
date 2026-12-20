"""Make local tuning copies. No writes to Sound Recordings or Paath state."""
from pathlib import Path
import json, subprocess, sys, wave
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(ROOT))
from recorder.background import render, digest

def prepare(name, file, channels):
    folder = HERE/name
    folder.mkdir(exist_ok=True)
    src = Path.home()/"Documents/Sound Recordings"/file
    ff = Path.home()/"AppData/Local/Programs/Stremio/ffmpeg.exe"
    raw = subprocess.check_output([ff,"-v","error","-i",src,"-ar","16000","-f","s16le","pipe:1"])
    x = np.frombuffer(raw,"<i2").reshape(-1,channels).astype(float)
    if channels == 2:
        print("Correlation",np.corrcoef(x.T)[0,1],"max delta",abs(x[:,0]-x[:,1]).max())
    y = x.mean(axis=1)
    print(name,len(y)/16000,"peak",abs(y).max(),"rms",np.mean(y*y)**.5,digest(src))
    path = folder/"reader.wav"
    with wave.open(str(path),"wb") as w:
        w.setparams((1,2,16000,0,"NONE",""))
        w.writeframes(y.round().astype("<i2").tobytes())
    rms = 10*np.log10(1+np.mean(y[:len(y)//1600*1600].reshape(-1,1600)**2,axis=1))-90.31
    print("dBFS level per 0.1s, 0 below -60, 9 above -15")
    for i in range(0,len(rms),100):
        print(i//10," ".join("".join(str(int(np.clip((v+65)//5,0,9))) for v in rms[j:j+10]) for j in range(i,i+100,10)))
    manifest = render(folder,{"reader":path},digest(src))
    if manifest["tracks"]["reader"]["input_sha256"] != digest(path):
        raise ValueError("Different source. Use a fresh take folder.")

if __name__=="__main__":
    prepare("a","Recording.m4a",2)
    prepare("b","Recording (3).m4a",1)

