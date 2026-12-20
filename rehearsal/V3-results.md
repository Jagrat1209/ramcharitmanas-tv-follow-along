# V3 rehearsal report · 17 December 2026

**Expanded recording results.** The [past Paath comparison](past-paaths/README.md) adds 11 new clips and identifies the previously unmarked second challenge. Across all 29 eligible changes, V2 got 10 within two seconds and V3 default got 9. Both missed all 18 group changes. Use Manual for group singing. The original three-take results below remain available for comparison.

**Use Manual or Suggest with an operator for the event.** Neither V3 setting has demonstrated 95% on the available recordings. The TV responds substantially faster. The recognizer still cannot follow the previous year's alternating group reliably. The best supported use of the early-ending option is steady solo singing in rehearsal.

## Timed recording replay

Each entry below uses real inference at recording speed on this laptop. The timer runs from the marked next-block start to publication of the suggestion, including analysis and any wait. The TV and operator response are measured separately. Only successful proposals contribute to medians. Missed transitions stay in the denominator.

| Version | Clip | ≤2 s | ≤0.5 s | Median (s) | Slowest (s) | False | Median analysis (ms) |
|---|---|---:|---:|---:|---:|---:|---:|
| V2.6.2 | Reader A | 4/4 | 0 | 1.216 | 1.836 | 0 | 664.0 |
| V2.6.2 | Grandmother | 6/7 | 2 | 0.768 | 2.178 | 0 | 667.9 |
| V2.6.2 | Group | 0/3 | 0 | — | — | 0 | 675.4 |
| **V2.6.2** | **Pooled** | **10/14 (71.4%)** | 2 | 0.768 | 2.178 | 0 | — |
| V3 default | Reader A | 2/4 | 0 | 1.967 | 2.353 | 0 | 633.2 |
| V3 default | Grandmother | 7/7 | 0 | 1.327 | 1.771 | 0 | 630.9 |
| V3 default | Group | 0/3 | 0 | — | — | 0 | 582.9 |
| **V3 default** | **Pooled** | **9/14 (64.3%)** | 0 | 1.364 | 2.353 | 0 | — |
| V3 early trial | Reader A | 4/4 | 1 | 0.811 | 1.542 | 0 | 423.5 |
| V3 early trial | Grandmother | 7/7 | 3 | 0.801 | 1.446 | 0 | 472.0 |
| V3 early trial | Group | 0/3 | 0 | — | — | 0 | 475.6 |
| **V3 early trial** | **Pooled** | **11/14 (78.6%)** | 4 | 0.801 | 1.542 | 0 | — |

The early trial got all 11 solo changes inside two seconds and all three group changes were missed. Four proposals arrived in 0.3–0.5 s. Its slowest successful proposal was 1.542 s, compared with 2.178 s for V2. Its pooled median was 33 ms slower than V2. The default lost two on-time changes on reader A while gaining one on the second reader.

The pooled result includes reader A, a tuning take. For the two recordings labeled evaluation in the original library, the scores are V2.6.2 6/10, V3 default 7/10, V3 early trial 7/10. These are repeat comparisons on known recordings. Reader A's times came from estimated CTC cues. The second reader's timings were marked before the earlier test. The group marks are approximate and have not been confirmed by a reader. The second unmarked challenge has no trusted starting passage and no score. No copies of the same take were added as extra readers.

All runs use the same WAV fingerprints, marks and book. The V2 run used code restored from the byte-checked V2.6.2 ZIP. V3 uses the same local model. The scorer accepts correct proposals and simulates manual recovery after misses. On the group recording the two recoveries are excluded from the score. Unattended Auto cannot perform those simulated corrections. There are two marked pauses and three refrains across the three originals, including a refrain before a दोहा in the group recording. No original has a marked repeat or handover. No model receives a cue-sheet position or beat forecast to authorize a move.

Timings depend on how much singing falls in each window and on laptop load. The default first-doha run had one 2.27 s analysis while the backup was being created. The stale result was dropped. The early-ending run had faster inference overall. A head-to-head difference between these runs cannot all be attributed to prediction. The paired test below isolates the decision rules.

## From recognition to the TV

A repeatable Edge test supplied 16 already-recognized adjacent matches per version to the actual Auto handler with a disposable position. The same book, loopback server, disk save and TV code ran in each test. Times in milliseconds are from entry to the decision handler. The browser observer measures DOM changes, two animation frames as an estimate of first display, and completion of the Web Animations promises. It cannot measure panel scanout, HDMI processing or the singer's distance from a microphone.

| Median over 16 moves | V2.6.2 | V3 |
|---|---:|---:|
| Handler returned after save and logging | 9.6 | 26.7 |
| TV current block changed in DOM | 184.9 | 33.9 |
| First frame estimate | 213.0 | 53.1 |
| Animation finished | 504.5 | 187.0 |

V2 polled every 350 ms and animated for 300 ms. V3 holds one local request open until the saved position changes or a one-second heartbeat expires. Waiting releases the lock. A restart gives the display a fresh cursor. The 145 ms transition brings the active verse to full contrast while the text is moving. Interrupted movements continue from their on-screen positions. Reduced motion remains instant. These timings include real atomic file saves. Save performance varied and was slower in this V3 fixture run.

### Integrated Auto practice

A separate muted Edge session ran **Practice in Auto** with **Hindi · early चौपाई endings** and **First doha · Hindi alignment**. The model heard only elapsed WAV samples. The operator started on the first marked passage. The known-playback matcher was off. Times follow the server's playback clock. The timing instrument used the actual decision callback and the TV's browser frame observer.

| Change | Cue | Analysis (ms) | Mark to decision (ms) | Decision to frame (ms) | Mark to frame (ms) | Mark to settled (ms) |
|---|---|---:|---:|---:|---:|---:|
| 1 | Predicted ending | 431 | 567 | 13 | 580 | 712 |
| 2 | Predicted ending | 430 | 462 | 22 | 484 | 627 |
| 3 | Next block | 448 | 2,231 | 17 | 2,248 | 2,393 |
| 4 | Next block | 450 | 721 | 27 | 748 | 882 |

**3/4 within two seconds, zero false moves.** Median to first frame was 0.664 s. Median to settled was 0.797 s. Only one first frame fell in 0.3–0.5 s. The goal is unproven. The third change needed more recognizable audio. This run stayed on the final दोहा through जयकार and the refrain. This is a second measurement on the same recording and is excluded from the timed table.

## Prediction on identical model output

For each WAV, a separate diagnostic produced one set of acoustic frames on a common 600 ms grid. Each policy saw exactly the same past sound. A simulated 550 ms analysis cost removes machine load as a variable. This experiment compares decisions, not live latency. The extra stress row uses reader A with two inserted pauses, two inserted final-phrase repeats, seeded noise and a 65 ms reflection. It is modified audio, not an independent recording.

| Policy | Original ≤2 s | Median on matched (s) | Original false | Stress ≤2 s | Stress false |
|---|---:|---:|---:|---:|---:|
| Opening only | 11/14 | 1.530 | 0 | 1/4 | 0 |
| Ending alone | 11/14 | 1.350 | 0 | 1/4 | 3 |
| V3 default | 11/14 | 1.480 | 0 | 1/4 | 0 |
| V3 early trial | 11/14 | 1.350 | 0 | 1/4 | 0 |

The ending-only rule was rejected for the default. In the modified audio it proposed moves during one pause and twice with a repeat overlapping the observation. Two were published before the marked start. The third used audio from a marked repeat. These false proposals do not earn credit. The default uses a distinct opening and can shorten the required opening when the final words have been located. The optional trial requires advancing locations near the end, a strong ending match, and a continuing input check using sound received during analysis. It waits for at least 860 ms from the analyzed audio edge, including time spent decoding. Neither Hindi mode predicts across a दोहा. A completed repeat with continuing sound can still fool the trial.

## What was tested

- **Scripted fixture** passed 4/4 with no false proposals in its pause, repeat or handover. Its 1.12 s median is simulated.
- **Full-book synthetic check** matched 5,692/5,692 eligible adjacent pairs with zero proposals on repeated current openings. This used ideal consonant peaks from the first 24 code points, an extra राम, and substitutions within the व/ब, श/ष/स and ण/न sound families. It tests indexing and matching logic only. It does not establish dialect or microphone accuracy.
- **51 automated tests** passed. They include manual and phone corrections during inference, stale results, input dropout, unsupported forms, save failures, restart, ambiguous phrases, जयकार and refrain holds.
- **Windows launchers** passed on temporary files, including V3 restart, practice through the local model and both V2 entry points. The V2.6.2 ZIP and original save were hash-checked. The original save remains at `kishkindha-p0702-02`. No V3 live position was created during testing.
- **Browser checks** passed in headless Edge using the operator, TV and a paired phone-sized browser over loopback. They covered a page २४ preview, five-block layout and consistent print widths at 720p and 1080p, arrow repeat and focus, दोहा navigation, reduced motion, fullscreen, offline hold and recovery. The simulated phone used the real browser PIN form. No phone was exposed to the LAN.
- **Signal processing** uses overlapping local CTC windows with up to 3.1 seconds of recent sound evidence. A spectral floor estimate attenuates persistent backing, and faint input must show modulation. Similar consonants compete against current and nearby text. Refrain and chant candidates compete around both sides of a दोहा. The model weights are unchanged. No improvement on the noisy group was observed.


**Live microphones and physical displays.** No new microphone speech, house feed, physical phone, HDMI output or room test was captured. Older V2 microphone logs have no independent marks. They cannot establish accuracy or timing. Distance, dialect diversity, music and handovers need new independently marked sessions. The strongest negative evidence is the actual group recording, where the model never found enough distinctive sounds. Rhythm alone cannot distinguish the refrain from another block.

## Reproduce locally

From the root folder with the private recordings and local model present, run one timed job at a time. These commands create a fresh output directory. The app starts in Manual and the test launchers use throwaway saves.

```powershell
$py = '.\.venv-audio\Scripts\python.exe'
$out = Join-Path $env:TEMP ('paath-v3-' + [guid]::NewGuid().ToString('N'))
foreach ($mode in 'v2','v3','paced') {
    & $py -X utf8 benchmark_v3.py $mode $out
}
& $py -X utf8 compare_prediction.py "$out\frames" --generate
& $py -X utf8 compare_prediction.py "$out\frames" --out "$out\policies.json"
& $py -X utf8 replay.py fixture --out "$out\fixture"
& $py -X utf8 tests\book_probe.py
& $py -X utf8 -m unittest discover -s tests
& .\tests\launch_checks.ps1
```

The browser checks need Node, Playwright on the module search path, and Edge. Run `node tests/display.cjs versions/paath-v2 v2-tv.json`, `node tests/display.cjs . v3-tv.json --controls` and `node tests/display.cjs . practice.json --practice` with fresh filenames. The V2 command uses the local extracted backup. The local [timed logs and browser samples](v3/) use the names `v2`, `v3` (default) and `paced` (early trial). [Final paired policies](v3/final-policies.json), [integrated practice](v3/practice.json) and [book fixture](v3/book-probe.json) are separate. Private logs and cached model outputs stay outside release ZIPs. These local links require the working folder.
