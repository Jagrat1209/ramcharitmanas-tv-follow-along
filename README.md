# Ramcharitmanas TV follow-along · V3.2

## Start from a fresh clone

Use Windows with 64-bit Python 3.14. Run `git switch Jagrat` or `git switch Ujwal` for your own branch. Use `main` as the shared baseline.

Double-click **Launch Paath.cmd** for manual operation. The book index, printed lines, fonts, and web interface are included. For rehearsal use **Launch V3.cmd** with its separate position. See [Start Here](START%20HERE%20-%20Paath%20V3.md) for controls.

For the optional microphones and recognition models, follow [audio setup](#restore-the-optional-audio-tools-after-extracting-a-snapshot). The repository excludes voice recordings, local models, saved positions and session logs. References to existing takes in the rehearsal guides describe the original laptop. Record new samples with **Paath Recorder.cmd** or import your own recordings.

Run the test suite from the project root with `python -X utf8 -m unittest discover -s tests`. Use the audio environment's Python for NumPy tests. Tests requiring private takes or models may be skipped. Start with `paath.py` for navigation and server state, `web/` for the displays, `live_suggest.py` for microphone tracking, and `alignment.py` for recognition.

For automatic changes after a missed line, choose **IndicWav2Vec · Hindi → Balanced → Predictive fallback on → Start Auto**. A yellow clock in the TV’s lower left marks estimated timing. [TV symbols and test results](rehearsal/pickup/PREDICTIVE.md)

For the event, open [Start Here](START%20HERE%20-%20Paath%20V3.md). [K9 rehearsal results](rehearsal/pickup/README.md) cover two alternating singers, missed lines and simulated instruments. The [earlier results](rehearsal/V3-results.md) include the crowd recordings.

V3.2 can listen to the combined K9 receiver and a room mic at once. Under **Audio controls** select the receiver as the main input and the built-in array as the room input. Use **Test input** before starting. A third Windows WASAPI device can be added when a second receiver is connected. The selected input supplies the recognizer. The other meters stay visible. Use **Start Suggest** with an operator for this Paath. Use **Balanced** on the laptop or paired phone. See [V3.2 replay results](rehearsal/pickup/EVENT.md) before using Auto.

An offline Windows app for following the Paath. The TV displays the original printed blocks from page **१७** through **१०४७**. Suggest and Auto cover **5,859 चौपाई and दोहा blocks** across all seven kāṇḍs, through उत्तरकाण्ड दोहा **१३० (ख)**. The opening invocations, श्लोक, सोरठा and छंद use manual controls. See [text coverage and verification](TEXT%20COVERAGE.md).

## Live word highlight on the TV

While Suggest or Auto is listening, the TV colours the current चौपाई or दोहा word by word as it is sung (gold on चौपाई, cream on दोहा). If words are not recognised, the colour keeps moving at the singers' recent pace and never sticks on the last recognised word. It holds during silence, refrains and lost input, and moves back only when a repeated line is confirmed. With **Predictive fallback on**, Auto also moves on at that pace: when the colour has reached the end of a चौपाई and singing has gone on for 1.5 seconds more, the TV moves to the next चौपाई or दोहा. It does this at most twice in a row before a recognised word is needed again. After a दोहा (and after a छंद, which is manual), singers add lines that are not in the book, so the move to the next line there waits for its words. Tick **Whole line instead of words** to colour the full line being sung (half a दोहा or चौपाई). The two singers alternate lines; the app learns, from lines it recognises, whether it can hear the change of singer, and once reliable uses it to switch to line 2 and to move on when line 2 ends (never out of a दोहा). The operator page shows the share of lines and words detected so far and how each move was made. While listening, each passage is saved as a short labelled clip in `training-data/` for training a better recogniser (see `training_clips.py`). A thin bar along the bottom of the TV shows how far through the whole book the Paath has reached. Turn the highlight off under **Audio controls → Highlight sung words on TV**. Manual mode shows no highlight.

The word positions come from `word-boxes.json`, built from the printed images by `tools/build_word_boxes.py` (needs Pillow). 97.6% of printed lines have exact word positions; the rest sweep evenly across the line.

## Show V3 with the supplied recording

1. Double-click [Launch V3.cmd](Launch%20V3.cmd). The first doha replay opens in your browser. Keep the server console open. If an older version is running, the launcher chooses another local address and prints it in the console. Double-clicking again reopens the same V3.2 session.
2. Choose **Play** and **Full screen** to see the prepared demonstration. The orange highlight follows 18 saved phrase cues in the four चौपाई blocks and दोहा १. The doha stays on screen for जयकार and मंगल भवन. **Space** plays or pauses, **←** and **→** seek five seconds and **F** toggles full screen. This page uses estimated timings and never moves the shared position.
3. To measure the recognizer, choose **Rehearsals** → **Load first doha with marks** → **Run timed replay**. This uses the local Hindi model against the text and takes about 102 seconds. The run is silent. Inspect delays in **Test the recognizer** and select any result to review the recording around its start. Use **Compare readers and recordings** to see cumulative coverage. This first take is always for tuning.
4. To see real suggestions while playing the recording, choose **Live controls** → **Open TV display**. Under **Audio controls** select **First doha · Selected model** in **Practice without a microphone**. Click **Go to first marked passage**, then **Practice with recording**. The mic remains off. The first suggested opening is **सुकृति संभु तन बिमल बिभूती**. Only you or the paired phone can move the TV. Press **Next** when correct. **Manual** ends practice.
5. The alternative **First doha · Match known playback** compares the recording with itself. Use that option to demonstrate playback matching only. For a new saved tuning take, select the reader and timestamp instead. Use **Go to first marked passage** before starting. This button is an explicit manual jump on the rehearsal operator.

The rehearsal operator and its TV share `position-v3.2-rehearsal.json`. The launcher uses port 8786 by default and can also use 8796, 8806, 8836, 8856 or 8876 if needed. Use **Open TV display** and the phone QR from the same operator window. A TV tab left open on another version still follows its original session. The marker and silent tests never change either saved position. For the event use **Launch Paath.cmd**. The earlier app remains separate in **V1.4.2 Manual** on this laptop.

## Start the regular operator on Windows

1. Connect the TV over HDMI. Press **Windows + P** and choose **Extend**.
2. Double-click [Launch Paath.cmd](Launch%20Paath.cmd). The launcher uses Python 3.8 or later and opens the operator. It normally uses port 8765 and can use 8775, 8815, 8825, 8845 or 8865 when the preferred address is occupied. Use the address printed in the console and keep that window open.
3. Click **Open TV display**. Move the display window to the TV by dragging it or pressing **Windows + Shift + Left/Right**. Double-click the TV view to go full screen, then return focus to the laptop controls. Press **Esc** to exit fullscreen.
4. On either the operator or TV page, press **→** for the next block and **←** for the previous block. **↓** jumps to the next दोहा and **↑** to the previous दोहा in printed order, including separate stops for (क) and (ख). The shortcuts work in fullscreen. Click the verse first if a text box or selector has focus. In **Quick jump**, choose a kāṇḍ and click **Go to kāṇḍ**, or enter a number such as **10**, **१०**, or **१० (ख)** and choose the matching passage. **Jump to a passage** finds a block by printed page and previews its text.

The app serves its pages and assets from the laptop. The laptop and HDMI display work with Wi-Fi off. The launcher reports the local URLs in its console if the browser does not open automatically. [Noto Sans Devanagari license](web/assets/OFL.txt)

## Pair a phone

1. Connect the laptop and phone to the same trusted, non-guest Wi-Fi. The Wi-Fi needs to stay connected even if the internet is down.
2. On the laptop, expand **Phone controls**. Select the laptop’s Wi-Fi address and click **Enable phone access**. The laptop shows a link, QR code and six-digit session PIN.
3. Scan the QR code with the phone camera and tap the link, or type the full `http://` address shown on the laptop into your phone’s browser. Enter the PIN and tap **Unlock controls**.
4. Use the large **Previous** and **Next** buttons or either jump control. Both screens control one session. **Audio controls** on a paired phone can start the laptop microphones, test levels, change modes, stop listening and accept a suggestion. Phone audio stays off. Recording practice and the library stay on the laptop. To end phone access, click **Turn off phone access** on the laptop. Enabling it again generates a fresh PIN.

If your phone browser cannot keep the paired session, open the displayed link directly in Safari or Chrome and allow site cookies. If the phone cannot connect at all, check that both devices are on the same Wi-Fi and that Windows permits Python through the firewall on that trusted private network. If the laptop changes networks, turn phone access off, refresh the network list and enable it again.

## Reading and recovery

- Each move advances one bold block as printed. The TV shows up to three blocks (previous, current, next) at one constant print size. A long छंद or श्लोक keeps that size; the previous block is left out while it is on screen. Open `/tv?blocks=2` for current and next only, or `/tv?blocks=5` for the older five-block view. High-resolution verse images keep the printed spacing, दंड, numbers and suffixes in their original positions.
- The TV shows the kāṇḍ at the top left and the doha at the top right. Between dohas, the right label shows the upcoming doha. The seven kāṇḍs and their numbered dohas and sorathas are indexed by the edition's printed labels.

The TV holds its last passage when the connection drops. The laptop shows the connection status. To restart, press **Ctrl+C** in the console or close it, then run the same launcher. The app resumes the saved block. Close or reopen the display as needed.

The [passage index](passages.json) stores printed pages, zero-based PDF indices, verse numbers and regions in `book-ink.zip`. The regular launcher saves to `position-v3.2.json` and inherits the first available previous position in version order on first launch. The rehearsal commands below use `position-v3.2-rehearsal.json` on a separate local port. Phone PINs are for the current pairing session only. The original manual release can run from its own extracted folder and position file. [Version history](versions/README.md)

## Run the Windows replay fixture

Open PowerShell in this project folder. Run the fixture and the manual-override checks.

```powershell
$python = '.\.venv-audio\Scripts\python.exe'
$fixture = Join-Path $env:TEMP ('paath-fixture-' + [guid]::NewGuid().ToString('N'))
& $python -B replay.py fixture --out $fixture
& $python -B -m unittest discover -s tests -v
```

The fixture creates a 17-second WAV made of synthetic tones, matching JSON, and a replay log. It injects scripted transcripts and uses a simulated clock. Its 4/4 transitions within two seconds and zero false proposals exercise the replay logic. The 1.12-second median is simulated. A separate local Whisper smoke test sent three four-second tone windows through the Hindi transcription endpoint and took approximately 350–390 ms per request on this laptop. Both checks use fixture audio. See the real recording results below.

## Mark a recording on Windows

[Optional Hindi reading sheet](output/pdf/Paath-reading.pdf) · Either page includes a doha and the return to the next chaupai. The first page starts at **बंदउँ गुरु पद पदुम परागा** and the second at **मुद मंगलमय संत समाजू**. Use whichever is convenient or send existing recordings.

Use normal singing. Keep any extra राम, pauses, repeated lines, जयकार, मंगल भवन and दीन दयाल in the audio. When possible include the next चौपाई after a दोहा so we can test when to resume. The first recording ends before that transition.

1. Double-click **Launch V3.cmd** → **Rehearsals**. In Edge choose an audio file or video clip. The browser takes the audio from supported WAV, MP3, M4A or MP4 files and converts it locally to 16 kHz mono. Use a short excerpt for longer videos. Import accepts files up to 192 MiB, with a 64 MiB PCM limit of about 34 minutes.
2. Enter a **Reader** label. Choose **Tuning** to improve the tracker. Reserve a different reader's untouched recording for **Independent evaluation** before trying the model on it. The first save fixes its role. Tuning takes can be used in Practice. Evaluation takes have manual marks only. Use the same label for a reader each time. Do not split copies of the same recording between sets.
3. Search by a Hindi word or printed page, such as **१०२७**, or select the starting block. The default is **बंदउँ गुरु पद पदुम परागा** on page १९. The marker covers all 6,166 printed blocks across the seven kāṇḍs. Mark each printed block once. The recognizer supports 5,692 adjacent चौपाई and दोहा transitions.
4. Play and tap **M** or click **Mark passage start (M)** at the start of the first block and each consecutive block, including manual-only forms. Do not tap for an extra राम, for every दंड or for a repeated line. Use **Undo last mark** for a mistaken tap. Click the waveform to seek, use **Zoom to 10 s** for detail and, with focus on the waveform, use **←** or **→** for 0.1-second steps and **Space** for playback. Select a saved time to hear from a second earlier, then adjust it with **−** or **+**.
5. For **Tuning** only, after marking the first passage you may click **Estimate remaining starts**. This saves a copy and uses later audio to estimate starts. Listen to check each estimate. Use **M** to continue if it stops early. The estimated marks cannot qualify as independent evidence.
6. Choose **Pause**, **Repeat**, **Handover** or **Post-दोहा refrain** and mark the start and end of each such interval. For a repeat, mark only the extra rendition. For the post-दोहा interval, mark from the end of the doha to the next printed opening or the end of the clip. A single marked block plus an interval is enough to check holding. Use a separate excerpt after a jump or restart. For evaluation, confirm the checked timings.
7. Click **Save on laptop** to preserve a revision or **Run timed replay** to save and score it. The latter runs at recording speed and can be cancelled. Reopen a saved take or earlier revision from **Saved takes**. Corrected marks need another timed test. Saved audio, marks and reports stay under `rehearsal/takes`. The original file stays untouched. **Save marks JSON** exports the marked passage IDs and times with the WAV fingerprint. Keep **Save converted WAV** and that JSON together when exporting a converted clip.

**Compare readers and recordings** uses the latest marks and their most recent completed test on this version. Each take counts once. It pools individual transitions, separates tuning from evaluation and shows coverage of eligible changes. Duplicate detection compares audio samples and patterns of loudness. It cannot identify singers or reliably catch different excerpts. Keep one reader's untouched takes for evaluation and freeze the recognizer settings first. The comparison JSON contains reader labels and results, so keep it private.

## Start Suggest or Auto on Windows

For the wired and wireless mics at the house, use the [microphone setup guide](MIC%20SETUP%20-%20Paath%20V2.md). **Test input** shows the live level for up to 30 seconds on any passage. Windows WASAPI inputs appear first. Use **Show compatibility inputs** only when you need the other drivers.

1. Open **Launch Paath.cmd** for the main session or **Launch V3.cmd** → **Live controls** for the isolated rehearsal. Choose your starting passage manually. Select a supported चौपाई or दोहा with an eligible next block.
2. Open **Audio controls**, select **Balanced**, choose the Windows microphone connected to the main feed and click **Start Suggest**. The model loads locally. Check the meter, input status and proposed next passage. **Analysis** measures processing time per window. Actual suggestions take longer because the singer must first provide enough identifiable sound.
3. Use the existing laptop or phone controls to move. Each accepted move discards old audio and proposals. The microphone pauses when either the current or following block is unsupported. It resumes for another eligible pair. **Manual** ends listening. In Suggest, press **Next** to accept a proposal.
4. Click **Start Auto** to apply each accepted proposal to the TV as it arrives. Only adjacent eligible blocks can advance automatically. You can correct the position from the laptop or phone. Use manual controls through श्लोक, सोरठा and छंद, including the final श्लोक. Use **Launch V3.cmd** → **Live controls** → **Audio controls** → **Practice in Auto** to try it on the recorded audio and the separate rehearsal position.
5. Choose **IndicWav2Vec · Hindi** under **Recognition model** for live singing. Keep **Balanced** as the tracking mode. To compare **Whisper Base** or **Whisper Small**, stop audio and select either model on the site. The local server starts on demand and closes when the session ends. The **External Whisper server** option retains support for a separately started server. **Match first doha recording** is for testing known playback only.

The default **Hindi audio alignment** follows the current चौपाई and uses recent progress to recognize a shorter, distinctive next opening. **Hindi · early चौपाई endings (trial)** can also move on a strong ending when the tracker has matched several points approaching the end and still hears enough sound after analysis. This is optional. An unexpected repetition or a noisy handover can fool it. It never predicts into a दोहा or out of one. The separate Whisper adapter retains the earlier 0.3-second wait on recognized endings. All audio modes stop at manual forms.

Live proposals, automatic moves and session details are logged beside the selected position file as `*.sync.jsonl`. The microphone audio is discarded after processing. Phone access excludes the recording, marker and Suggest controls. Each proposal records the cue. `next_block` and `confirmed_opening` use the following text, `paced_end` uses the trial prediction and `chaupai_end` marks an older ending cue.

## Compare recognizers and test disturbances

For a real, silent test without the browser, open PowerShell in the project folder. Stop other audio jobs and switch Suggest to Manual. Each run below writes a fresh log. To compare the original Whisper adapter, start **Launch Whisper.cmd** and add `'whisper'` to the engine list.

```powershell
$python = '.\.venv-audio\Scripts\python.exe'
$take = '.\rehearsal\reader-a\first-doha'
foreach ($engine in 'alignment', 'recording') {
    $log = "$take.$engine.$([guid]::NewGuid().ToString('N')).jsonl"
    & $python -B -X utf8 replay.py run "$take.wav" "$take.marks.json" --engine $engine --split tuning --log $log
}
```

See [V3 measurements](rehearsal/V3-results.md) for paired V2 and V3 results, [V2 history](rehearsal/Results.md) for earlier runs and [reader A notes](rehearsal/reader-a/README.md) for timing conventions. The Rehearsals page tests the default Hindi mode. For the trial mode use `--engine paced` on the command line or choose it in the operator before starting Hindi practice.

The first clip has estimated cues and was used for tuning. The known-playback matcher uses the same recording as its reference. Earlier Whisper and Vosk text checks found no usable transitions. None of these results measures accuracy on another singer. The first clip has no marked pauses, repeats or handovers.

V3 analyzes the newest 1.6 seconds, scheduling a new analysis every 320 ms or as soon as the previous one finishes if slower. It joins overlapping model outputs at their shared midpoint and retains up to 3.1 seconds of evidence. Microphone capture continues during inference in 40 ms chunks. On a manual move, input gap or silence, the next window starts a new recognition history. The recognizer receives no future sound or target timestamps. Replay simulates the operator accepting correct suggestions and correcting missed positions. It discards stale results. Known playback uses 1.4 seconds and Whisper uses 4 seconds. Add `--fixed-hops` for the older fixed timing grid.

To test edited copies with inserted pauses, repetitions, artificial noise and echo, run these commands. They use local temporary files and keep the source intact. They **cannot** count as independent tests.

```powershell
$python = '.\.venv-audio\Scripts\python.exe'
& $python -B -X utf8 alignment_checks.py
$prefix = '.\rehearsal\reader-a\stress-' + [guid]::NewGuid().ToString('N')
& $python -B -X utf8 alignment_checks.py --stress-log "$prefix.jsonl"
& $python -B -X utf8 alignment_checks.py --noise --stress-log "$prefix.noisy.jsonl"
```

**Auto starts off when Paath launches.** Use a different reader's independently marked take and the evaluation option above, or run `--engine alignment --split evaluation` with its confirmed evaluation JSON. The rehearsal target is at least 95% of eligible changes within two seconds, with no early, incorrect or distant suggestions and no false moves during pauses, repeats or refrains. See the [audio test results](rehearsal/V3-results.md) for the previous-year group recording and the remaining coverage needed before relying on Auto in the room.

### Restore the optional audio tools after extracting a snapshot

The current project folder is set up. The code ZIP excludes the private WAV, model files, logs, Python environment and saved positions. Restore `rehearsal\reader-a\first-doha.wav` from the original folder for prepared playback and practice. The player verifies the WAV against the cue sheet. Manual controls work with standard Python without audio dependencies.

For the audio engines on a fresh machine use 64-bit Python 3.14 and run these commands from the extracted folder. The Hindi model is the [quantized IndicWav2Vec Hindi ONNX model](https://huggingface.co/onnx-community/indicwav2vec-hindi-ONNX/tree/abfc14a6a5bc18d8757ec27d2dc03fe4e322b984).

```powershell
py -3.14 -m venv .venv-audio
& '.\.venv-audio\Scripts\python.exe' -m pip install -r requirements-audio.txt
$modelDir = Join-Path (Get-Location) 'audio-tools/indic-hi'
New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
$source = 'https://huggingface.co/onnx-community/indicwav2vec-hindi-ONNX/resolve/abfc14a6a5bc18d8757ec27d2dc03fe4e322b984'
foreach ($part in 'vocab.json','preprocessor_config.json','config.json','onnx/model_quantized.onnx') {
    $dest = Join-Path $modelDir (Split-Path $part -Leaf)
    curl.exe -fsSL --max-time 120 --retry 2 "$source/$part" -o $dest
    if ($LASTEXITCODE -ne 0) { throw "Could not fetch $part" }
}
if ((Get-FileHash -LiteralPath $dest).Hash -ne '6f4a307666a9bb7abb5193a899c19d1d9ad4051271c73b5b455cfefd99038b14') { throw 'Hindi model checksum mismatch' }
Write-Output 'Verified Hindi model'
```

For optional Whisper comparison also run the following.

```powershell
New-Item -ItemType Directory -Force '.\audio-tools' | Out-Null
$zip = Join-Path $env:TEMP 'paath-whisper-v1.8.3-x64.zip'
curl.exe --fail --location 'https://github.com/ggml-org/whisper.cpp/releases/download/v1.8.3/whisper-bin-x64.zip' --output $zip
Expand-Archive -LiteralPath $zip -DestinationPath '.\audio-tools\whisper'
curl.exe --fail --location 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base-q5_1.bin' --output '.\audio-tools\ggml-base-q5_1.bin'
```

Sources for the [Windows whisper.cpp release](https://github.com/ggml-org/whisper.cpp/releases/tag/v1.8.3), [multilingual base model](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-base-q5_1.bin) and [Windows audio input library](https://python-sounddevice.readthedocs.io/en/0.5.5/api/raw-streams.html).
