# Developer and test tools

None of these are needed to run the Paath. They need extra downloads, all kept inside
this folder and ignored by Git.

## Word positions for the TV highlight

`build_word_boxes.py` reads the printed verse images in `book-ink.zip` and writes
`word-boxes.json`, the position of every printed word. Run it again only if
`passages.json` or the images change. Needs Pillow in the audio environment:

```bash
.venv-audio/bin/python -m pip install --no-cache-dir pillow
.venv-audio/bin/python -X utf8 tools/build_word_boxes.py
```

On Windows use `.venv-audio\Scripts\python.exe` instead of `.venv-audio/bin/python`.

## Synthetic recitations

`tts_take.py` makes a spoken recitation of consecutive चौपाई and दोहा with a Hindi
text-to-speech voice, plus exact timings. It can add missed words (`--drop`), a repeated
line (`--repeat`), मंगल भवन after each दोहा (`--refrain`), a 4 s pause (`--pause`),
voiced but unrecognisable words (`--garble`, `--garble-openings`: played backwards),
three lines that are not in the book after each दोहा (`--extra`) and background noise
(`--noise SNR_dB`). `live_check.py` reports, among others, the longest time the highlight
stood still while the singers went on, and any Auto move during those extra lines. Spoken text is much easier than a sung group
Paath, so it checks the pipeline and timing logic, not real-world recognition.

Setup, in a separate environment so the app's pinned packages stay untouched:

```bash
python3 -m venv .venv-tts
.venv-tts/bin/python -m pip install --no-cache-dir piper-tts
mkdir -p audio-tools/piper
for v in pratham priyamvada; do for ext in onnx onnx.json; do
  curl -fsSL "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/$v/medium/hi_IN-$v-medium.$ext" \
       -o "audio-tools/piper/hi_IN-$v-medium.$ext"; done; done
.venv-tts/bin/python -X utf8 tools/tts_take.py rehearsal/tts/test --start baal-p0034-03 --count 8 --drop --refrain
```

## Live check

`live_check.py` plays a WAV in real time through the same tracker, Hindi model, Auto moves
and TV highlight used at the event (Balanced, Predictive fallback on, Start Auto), then
scores every move and the highlight against the truth file:

```bash
.venv-audio/bin/python -X utf8 tools/live_check.py rehearsal/tts/test.wav rehearsal/tts/test.truth.json
```

It reports moves on time (≤ 2 s), late, missed, early and skipped; how many simulated
operator corrections were needed; and how far the highlight was from the true position
(as a share of the passage; 0.05 is about one word).
