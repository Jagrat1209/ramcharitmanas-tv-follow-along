"""Verify local sources and restore missing WAVs without renumbering takes."""
import argparse
import hashlib
import json
import subprocess
import sys
import wave
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from recording_marks import level_pattern, same_pattern, sha256

ORIGINALS = ("reader-a/first-doha", "reader-b/grandmother", "previous-year/group", "second-challenge/clip")


def source_bytes(item):
    source = ROOT/"test data"
    if item["key"].startswith("z"):
        for archive in source.glob("*.zip"):
            with zipfile.ZipFile(archive) as z:
                if item["file"] in z.namelist():
                    data = z.read(item["file"])
                    if hashlib.sha256(data).hexdigest() == item["sha256"]:
                        return data
    else:
        data = (source/item["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() == item["sha256"]:
            return data
    raise ValueError("Source missing or changed: " + item["file"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", default=Path.home()/"AppData/Local/Programs/Stremio/ffmpeg.exe")
    args = parser.parse_args()
    refs = {name:level_pattern(HERE.parent/(name+".wav")) for name in ORIGINALS}
    for item in json.loads((HERE/"inventory.json").read_bytes()):
        key = item["key"]
        data = source_bytes(item)
        target = HERE/(key+".wav")
        if not target.exists():
            from io import BytesIO
            from tempfile import TemporaryDirectory
            with TemporaryDirectory() as tmp:
                original = Path(tmp)/Path(item["file"]).name
                original.write_bytes(data)
                pcm = subprocess.check_output([args.ffmpeg,"-v","error","-i",original,"-map","0:a:0",
                                               "-ac","1","-ar","16000","-f","s16le","pipe:1"])
            stream = BytesIO()
            with wave.open(stream,"wb") as w:
                w.setparams((1,2,16000,0,"NONE","not compressed"))
                w.writeframes(pcm)
            if hashlib.sha256(stream.getvalue()).hexdigest() != item["audio_sha256"]:
                raise ValueError(f"{key} decoded differently. Keep the original WAV.")
            with target.open("xb") as out:
                out.write(stream.getvalue())
        if sha256(target) != item["audio_sha256"]:
            raise ValueError(f"Audio changed: {key}")
        pat = level_pattern(target)
        dup = [k for k,v in refs.items() if same_pattern(v,pat)]
        if len(dup) != len(item["duplicates"]):
            raise ValueError(f"Recheck duplicates: {key}")
        refs[key] = pat
        print(key, item["duration_s"], dup)


if __name__=="__main__":
    main()
