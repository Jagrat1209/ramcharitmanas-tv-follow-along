# Reader A · first दोहा

The 101.481-second WhatsApp voice recording was decoded locally to mono, 16 kHz, 16-bit PCM. It contains the चौपाई leading into बालकाण्ड दोहा १ on printed page 20, जयकार and the first half of the मंगल भवन refrain. It ends before the next चौपाई. Release ZIPs include the timing file and this report. The voice and recognition logs stay private to the laptop.

## V2.1 measured results

The transcription was checked by the reader's family. The five times remain estimates from the original cue sheet. The samples below are repeated measurements of the **same four transitions**. They do not measure generalization to other singers, live microphones, reader changes or a noisy gathering.

| Laptop test | Within 2 s | Late | Never suggested | False | Median delay | Slowest | Median inference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original take, final silent replay | 4/4 | 0 | 0 | 0 | 1.296 s | 1.489 s | 534.0 ms |
| Original take, interactive operator and TV, server clock | 2/4 | 2 | 0 | 0 | 1.782 s | 2.087 s | — |
| Edited copy with two pauses and two repeats | 4/4 | 0 | 0 | 0 | 1.393 s | 1.941 s | 537.1 ms |
| Same edits plus synthetic noise and reflection | 2/4 | 2 | 0 | 0 | 1.653 s | 2.567 s | 551.6 ms |

The first row used the generic Hindi text alignment path at normal playback speed, with the estimator off. Individual server proposal delays were 1.087, 1.321, 1.489 and 1.271 seconds. Timing includes inference and waiting for enough audio. The model receives only audio through each window's end, the manually selected position and book text. The evaluator checks the cue sheet and simulates the manual response.

The interactive run used muted Edge with the TV and operator in separate browser pages. Measured at the first observation of each displayed suggestion, the server's recording clock was 1.534, 2.029, 2.087 and 1.076 seconds past the estimated starts. This includes client polling and the observation request. Browser playback lagged the server clock by about 0.17 s. Each of the four changes required an explicit Next click and the TV held on the doha during the ending. No physical microphone or HDMI hardware was involved.

The last two rows used synthetic two-second pauses, copies of two preceding phrases, and the original tail. The noisier test added seeded noise at one tenth of the recording's RMS level and a 20% reflection after 65 ms. Neither test proposed a move during the pauses, repeats or refrain. Real pauses, handovers and repeats are unmeasured. See `alignment-v2.1-release.replay.jsonl`, `v2.1-release-stress.replay.jsonl` and `v2.1-release-stress-noisy.replay.jsonl` on the laptop. All test recordings derived from this take belong to tuning.

### Development checks

The generic model weights are unchanged. V2.1 improves how the app compares acoustic sounds at the ending and opening of adjacent passages, combines overlapping windows and schedules inference. It never treats a completed line or a quiet gap alone as evidence of a transition. A manual move clears accumulated evidence. The optional offline cue estimator sees later audio and is excluded from independent scoring.

Early V2.1 runs before combining windows reached 4, 3 and 2 on-time suggestions out of four. Three later trials with overlapping evidence reached 4/4 each, with median delays of 1.406, 1.347 and 1.284 seconds. The initial artificial pause and repeat test had two late changes. Subsequent checks led to the separate quiet-gap handling in the final version. All results are sensitive to CPU load and the timing of the audio windows.

**No-go for Auto.** The next useful test includes the post-दोहा refrain followed by the next चौपाई. Use genuinely new audio with separate reader labels, keep a reader out of tuning, mark the starts independently and report how many of the 68 eligible changes were covered. The 95% target has not been demonstrated on independent audio.

## V2.0 results on the actual recording

The prepared player uses 18 estimated phrase cues, derived from the Hindi model’s acoustic peaks in the same recording. The estimated block starts in [the cue sheet](first-doha.marks.json) are 1.04, 19.96, 35.96, 52.16 and 68.72 seconds. The end hold starts at 82.8 seconds. मंगल भवन starts near 93.38 seconds. The timing estimates have not been independently checked by ear.

| Playback-speed test | Within 2 s | Late | Never suggested | False | Median delay | Slowest | Median inference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hindi CTC alignment | 0/4 | 4 | 0 | 0 | 3.327 s | 4.210 s | 812.7 ms |
| Acoustic match to the identical take | 4/4 | 0 | 0 | 0 | 0.749 s | 0.922 s | 38.7 ms |

Both tests replayed the WAV in real time on this laptop. Delay includes buffering and computation, before browser refresh. Both held through the marked ending. There are no marked pauses, repetitions or handovers in this take. No real-audio result is available for those cases. See `alignment.replay.jsonl` and `recording.replay.jsonl` in the working folder.

The first method uses the book text, a Hindi model and a manually set anchor. The second searches the saved take for the best matching sound pattern, then looks up the corresponding cue. It is useful for practice and cannot establish accuracy on another rendition. These are tuning runs on four transitions. **Keep Auto off** for the live event.

## Main recognition check

Whisper Base q5_1 used four CPU threads, a four-second window, a half-second hop and Hindi transcription. The diagnostic sent all 203 windows to Whisper. None produced a next-block match when checked from the plausible anchors in this clip. Median inference time was 515 ms, and the 95th percentile was 2,178 ms. These are request times, measured on the laptop. The diagnostic did not measure onset-to-suggestion delay.

A separate 14-window comparison used the same generic Hindi/Awadhi script prompt with Base and Small. Neither produced a next-block match. Small timed out twice and had a 1,930 ms median among completed requests. Base with that prompt had a 1,625 ms median. The optional Whisper launcher uses the original Base configuration.

## Vosk Hindi comparison

Vosk Small Hindi 0.22 streamed the same WAV in 203 half-second chunks. The same passage matcher checked the resulting text against the same candidate positions. Vosk took 92 ms per chunk at the median and 221 ms at the 95th percentile to decode and return its partial or final result. It produced zero next-block matches, including when the matcher was given older words without the timestamp freshness filter. The timed run also produced no recognizable refrain match.

The model vocabulary contained 76 of the 100 distinct normalized words in the six candidate blocks. Missing entries included सुअंजन, अंजि, and बिलोचन. The timings measure the streaming decode, and the recording still lacks a marked transition from the refrain to the next चौपाई. [Vosk model catalogue](https://alphacephei.com/vosk/models)

## Refrain hold

The single-mark replay started with दोहा १ selected late in the clip. The 93-second anchor approximately locates the refrain and serves as a test start. Replay recognized the refrain in two fresh windows at 97.0 and 97.5 seconds and made zero proposals during the marked interval. This tests holding through the refrain. It provides no measured transition into the following चौपाई.

The base diagnostic is in `base-windows.jsonl`, the Whisper model comparison is in `model-comparison.jsonl`, the real-time hold check is in `doha-01-refrain-hold.replay.jsonl`, and the Vosk comparison is in `vosk-small-stream.jsonl`. Independent accuracy, the two-second transition benchmark and behavior on the main mic in a crowded room remain unmeasured.
