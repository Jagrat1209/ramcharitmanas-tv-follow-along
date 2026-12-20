# Past Paath recordings · 17 December 2026

**Use Manual for group singing.** Neither recognizer proposed a single block change in the eleven new clips. Suggest is safe to monitor while an operator advances with the arrow keys. These results do not support unattended Auto.

To hear the evidence, open [Launch V3.cmd](../../Launch%20V3.cmd) → **Rehearsals** → **Saved takes**, pick **Past Paath** and click **Open**. Choose an entry under the results to hear the lead-in. The seek controls open one second before the estimated change. Use the audio play button. All twelve entries are in the private tuning library. Their approximate listening marks are unconfirmed. Saving an adjustment makes a separate revision.

## Real recordings at playback speed

| Recording set | V2.6.2 within 2 s | V3.0 default within 2 s | False suggestions V2 / V3 |
|---|---:|---:|---:|
| 11 newly supplied excerpts, 6 min 29 s | 0/14 | 0/14 | 0 / 0 |
| Older short challenge, now identified | 0/1 | 0/1 | 0 / 0 |
| Earlier noisy group | 0/3 | 0/3 | 0 / 0 |
| Earlier reader A | 4/4 | 2/4 | 0 / 0 |
| Earlier grandmother | 6/7 | 7/7 | 0 / 0 |
| **All marked recordings, 15 takes** | **10/29 (34.5%)** | **9/29 (31.0%)** | **0 / 0** |

All 18 group changes went completely undetected. Both versions missed the 95% rehearsal target, which would require at least 28/29. The pool combines tuning takes, reviewed recordings and approximate marks. It is a diagnostic sample. The singers and sessions may recur between clips.

| Metric over all 29 changes | V2.6.2 | V3.0 default |
|---|---:|---:|
| Within 0.5 s | 2 | 0 |
| Late, over 2 s | 1 | 2 |
| No proposal | 18 | 18 |
| Median delay on 11 successful proposals | 0.768 s | 1.364 s |
| Slowest successful proposal | 2.178 s | 2.353 s |

Delay starts on the marked first word and ends at publication of the proposal. Only the two solo recordings had successful proposals. Group delay is **unmeasurable**. No group transition reached the 0.3–0.5 s goal. On the new excerpts the median nonquiet analysis of windows at least 0.8 s long took 494 ms in V2 and 562 ms in V3. Machine load varied. Timing a single analysis cannot establish time to a successful move.

Both replay engines got the same audio, marks and book, using their normal scheduling. The original three runs come from the [first V3 report](../V3-results.md). The additional twelve ran here with each version's replay code, without reference playback or a live position. The scorer simulated six manual recoveries on the new clips for each version and two in the original group. These do not earn credit. Two moves into छंद are manual. The z7 run with a computer suspension was excluded and repeated. No inference runs on z7 because the next form is manual.

## What was heard

The [inventory](inventory.json) identifies the loose and ZIP sources, durations, WAV hashes and duplicate checks. The eight ZIP entries are z0–z7. The f numbers identify loose files in this inventory. f1, f2 and f6 reproduce the three original scored takes. f7 and f8 are two encodings of the same previously unscored challenge. Only f8 is counted. This leaves eleven new excerpts and one additional previously unscored change.

| Take | Opening book page | Eligible changes in seconds | What to listen for |
|---|---|---|---|
| [z0](z0.marks.json) | बाल २२२ | 24.26 | जयकार and मंगल भवन after दोहा २२५ |
| [z1](z1.marks.json) | सुन्दर ७१८ | 10.36, 21.95 | Alternating lines and drums |
| [z2](z2.marks.json) | लंका ८२३ | Hold only | Begin at दोहा ५२ at 6.18 s, refrain on both sides |
| [z3](z3.marks.json) | लंका ८४७ | 8.32, 22.47, 43.18 | Refrain **before** दोहा ७७ |
| [z4](z4.marks.json) | लंका ८५५ | 16.95, 37.73 | Added राम around half-lines, refrain after दोहा ८३ |
| [z5](z5.marks.json) | लंका ८६० | Hold only | कहते हैं कैलाशपति and सुनती माता पार्वती responses |
| [z6](z6.marks.json) | लंका ८६० | 6.82 | Responses recur between half-lines |
| [z7](z7.marks.json) | लंका ८६१ | Manual only | छंद at 30.69 s after responses and refrain |
| [f3](f3.marks.json) | लंका ८७३ | 9.75, 21.63 | Short चौपाई, refrain, then manual छंद at 33.64 s |
| [f4](f4.marks.json) | लंका ८९१ | 22.12 | First secure anchor at 8.26 s after the refrain |
| [f5](f5.marks.json) | लंका ८६२ | 9.48, 23.23 | Drum and alternating singers |
| [f8](f8.marks.json) | उत्तर १०२६ | 9.93 | सात्त्विक श्रद्धा धेनु सुहाई followed by जप तप ब्रत जम नियम अपारा |

Times are listening estimates, despite the decimal display. They mark the first printed word after added responses. The first passage sets the starting position. No score is assigned for an unknown passage before a clip begins. The 16 marked refrain and response intervals include the lead-ins before the first secure anchors in z2 and f4. Those lead-ins are skipped during replay. No dedicated silent pause, repeat or handover interval was inferred just because an alternating group changed singers.

## Why prediction did not help

V3 logged 601 windows in the 11 new clips and 59 in f8. None located progress within a चौपाई or detected its ending. The optional early rule requires a detected ending. It could not have fired on those same frames. This is a check of its prerequisite. The early mode was timed separately only on the original three recordings, where it got 11/14, including 0/3 in the noisy group.

A separate [short-opening experiment](thresholds.py) looked for distinctive consecutive consonants from the start of the next block in the saved V3 transcripts. It used the marks to give the detector the correct starting block each time and counted the first vote up to two seconds past each boundary. Two consonants produced two early votes, 16 misses and zero on-time votes. Three or four produced 18 misses. This does not justify weakening the live rule.

**Fixtures and devices.** No synthetic transitions enter this table. The prior 4/4 fixture and 5,692 ideal text pairs are separate. No new live microphone, physical phone, HDMI or TV test took place. The earlier browser timing measured about 53 ms from a recognized match to an estimated V3 frame. That speed cannot recover an unrecognized transition. A muted Edge check opened all 12 saved takes, checked their marks and intervals and sought to the recorded outcomes on an isolated server.

## Longer windows and percussion

For each of the 29 changes I tested one window ending 1.4 seconds before the mark and one ending 1.4 seconds after it. The model got the correct starting passage. This experiment uses the marks to choose ideal cuts. It does not measure continuous replay, listener reaction or TV delay.

| Single-window input | Group matches after cue | Solo matches after cue | Premature matches before cue |
|---|---:|---:|---:|
| 1.6 s | 0/18 | 6/11 | 0/29 |
| 3.6 s | 0/18 | 11/11 | 0/29 |
| 3.6 s with extra percussion filtering | 0/18 | 11/11 | 0/29 |

The [paired windows](probe-summary.json) show no gain from suppressing short broadband sounds. A [separate cost check](cost.json) alternated the two unmodified window sizes across all 11 solo openings. Median analysis took 429 ms with 1.6 seconds of input and 868 ms with 3.6 seconds. Starting analysis 1.4 seconds after each cue left 600 ms for processing. Six short-window matches and **zero** long-window matches made that deadline. The longer window is useful for offline identification on these solo recordings. The live V3 settings remain unchanged.

All 51 automated tests passed again. No release ZIP or live position was updated.

## Reproduce

Run from the project folder. The scripts read the private originals and model. Each output folder must be fresh. The library already contains the measured V3 runs.

```powershell
$py = '.\.venv-audio\Scripts\python.exe'
$d = 'rehearsal\past-paaths'
$out = Join-Path $env:TEMP ('past-paaths-' + [guid]::NewGuid().ToString('N'))
& $py -X utf8 "$d\decode.py"
& $py -X utf8 "$d\run.py" v2 $out
& $py -X utf8 "$d\run.py" v3 $out
& $py -X utf8 "$d\results.py" $out
& $py -X utf8 "$d\thresholds.py"
& $py -X utf8 "$d\probe.py" "$out\probe.jsonl"
& $py -X utf8 "$d\probe_results.py" "$out\probe.jsonl"
& $py -X utf8 "$d\cost.py"
```

The threshold diagnostic uses the saved [timed logs](timed/). The [pooled comparison](comparison.json) is generated by results.py. [Cue hashes](cues-sha256.json) identify the exact local marks. Private audio and logs remain outside the release ZIPs.
