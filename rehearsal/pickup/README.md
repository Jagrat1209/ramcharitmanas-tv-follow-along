# K9 pickup tests · 19 December 2026

**Use the combined receiver as Main, the laptop array as Room and Hindi audio alignment in Suggest.** Keep an operator on the arrow keys. [Setup steps](../../START%20HERE%20-%20Paath%20V3.md) and [per-change data](results.json) are available locally. The 95% target needs all nine changes on time on this sample. More independent singers and a paired room recording would still be needed.

## What arrived

| Local take | Original | Length | Content | Recorded signal |
|---|---|---:|---|---|
| K9 a | Recording.m4a | 114.97 s | अयोध्याकाण्ड, सुनहु राम … through सीस नवहिं …, pp. 450–451 | Two channels with effectively identical samples |
| K9 b | Recording (3).m4a | 138.13 s | अवगुन तजि … to दोहा 131, pp. 452–453 | Mono |

At 16 kHz the two channels in A differ by at most one 16-bit count and correlate above 0.999999. Neither file lets the software separate the two singers. The decoded full-clip RMS is approximately −38.7 dBFS for A and −14.8 dBFS for B. Some syllables fade or break up in each take. Relative level alone cannot establish microphone placement, the amount of noise suppressed in the receiver, or which noise will reach it on the day.

The app monitors up to three distinct Windows WASAPI inputs. A single K9 receiver uses one slot. With both clips and the laptop there are three physical microphones and two selectable signals. The third slot is for a separate receiver. The selector scores short-term level variation, clipping and recent activity. It favours pickups, requires sustained evidence to switch to the room, and supplies one current window to the CPU model. An ordinary change discards acoustic history, and a lost source also clears the timing estimate. If all inputs fail, use Manual. It does not assume fixed singer identities or add delayed room echoes to the pickup.

## Timed replay

Each real-time run used the same mono 16 kHz copies and hand-estimated marks. The starting blocks were supplied. Each later timestamp is the start of the next printed block, including the first sung words after extra material. Count changes within two seconds of those marks. The delay ends at publication of the proposal, excluding display and operator response. Only correct proposals contribute to the medians. A missed change can lead to a simulated manual correction at the next boundary. Independent passes schedule the newest window, so varying CPU load changes which sounds get analyzed. There was one scored pass per mode. A preliminary run with a mislocated first transition was excluded and repeated.

| Mode on originals | A | B | Within 2 s | Late | Missed | False | Median delay | Median analysis |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| V2.6.2 | 2/5 | 2/4 | 4/9 | 4 | 1 | 0 | 1.919 s | 500 ms |
| V3.1 default | 3/5 | 2/4 | 5/9 | 3 | 1 | 0 | 1.707 s | 415 ms |
| V3.1 alternating trial | 2/5 | 2/4 | 4/9 | 5 | 0 | 0 | 2.091 s | 438 ms |
| V3.1 sensitive trial | 2/5 | 2/4 | 4/9 | 4 | 1 | 0 | 1.995 s | 456 ms |

One V2 ending landed an estimated 42 ms after a mark, well inside its timing uncertainty. No proposal in any of these runs landed in the 0.3–0.5 second band. The default V3 analysis was about 85 ms faster than V2 on the median nonquiet model window. It also needed several windows of new words at some boundaries. After दोहा 128, the sensitive trial recognized the start of प्रभु प्रसाद in 3.006 seconds compared with 13.074 seconds for the default. One earlier transition took 2.110 seconds in this trial, compared with 1.999 seconds for the default. This small diagnostic does not establish a reliable winner.

The alternating trial recovered गुन तुम्हार … after the हनुमत refrain in 2.091 s using its new opening matcher. Neither timed cue fired on these original takes. The trial produced every proposal eventually, with one as late as 13.25 s. No V3 proposal was within 0.5 s. The default's 1.999 s hit and the trial's 2.091 s miss are close to the uncertainty in the marks. **The timing aid has no demonstrated accuracy advantage yet.** All V3 runs held during the two marked refrains. B begins scoring at 33.7 s after setup and introductory singing. A begins at 6.7 s after the false start. No score is claimed for the introductions.

The previously marked noisy group remains **0/3** with zero false moves in the new trial, as in [earlier V2 and V3 tests](../past-paaths/README.md). Previous group recordings had different voices, passages, distance and accompaniment. The pickup result is promising in comparison, but it does not isolate the effect of changing the microphone.

## Would lowering the threshold help?

**It helped on a controlled comparison, with some risk of a wrong move during chants.** The 95% rehearsal target is separate from the decision settings. The recognizer scores how well speech matches the next block and how far that block leads competing text. The numbers below are alignment scores, not probabilities.

In the [fixed-window diagnostic](sensitivity.json) every setting received the same saved model frames. Windows were 1.6 seconds wide, spaced 600 ms apart, with 500 ms of simulated processing per decision. This sampling differs from real-time replay, which processes the latest available audio as soon as the previous pass finishes. Compare rows within this experiment. A simulated pause and repeated phrase were tested by inserting silent frames and copying the last 4.2 seconds of the first sung line twice.

| Opening minimum / other minimum / lead | On time in A + B | Late | Missed | False in A + B |
|---|---:|---:|---:|---:|
| 3.65 / 4.8 / 1.45 · default | 3/9 | 4 | 2 | 0 |
| 3.45 / 4.35 / 1.15 | 3/9 | 4 | 2 | 0 |
| 3.1 / 3.8 / 0.9 | 3/9 | 6 | 0 | 0 |
| 2.8 / 3.3 / 0.7 | 3/9 | 6 | 0 | 0 |
| 2.5 / 2.9 / 0.5 | 4/9 | 5 | 0 | 0 |
| 2.7 / 2.7 / 0.6 · sensitive trial | 5/9 | 4 | 0 | 0 |
| 2.0 / 2.3 / 0.25 | 5/9 | 4 | 0 | 0 |
| 1.8 / 1.8 / 0.1 | 5/9 | 4 | 0 | 0 |

Every setting missed all three changes in the old group recording. No candidate moved early in the fixed-window pause or repeat. In the edited first-line-only take the sensitive rule recovered one additional on-time move. When only the second lines were audible it recovered none on time.

For a [separate control](negative.json), 20 real nonquiet chant windows containing at least four recognized consonant peaks were cycled through the 5,692 eligible book positions. Each position received one isolated window with no history. The default produced zero false matches, the sensitive rule produced two, and the most permissive rule produced nine. Both sensitive errors used the same chant window ending at 80.3 s in A. This test is deliberately mismatched and reuses audio. It cannot estimate an hourly false-move rate. The trial keeps the larger lead of 0.6 because relaxing it further showed no additional on-time benefit.

## Additional backing audio

The same K9 copies were mixed with a repeatable percussion and diffuse room track estimated from four earlier Paaths. The gain uses whole-recording RMS. A larger positive number means quieter added backing. This is a software stress test of default V3. There was no matching laptop recording, loudspeaker pickup test or measurement of the acoustic signal-to-noise ratio in the hall.

| Pickup above simulated backing | A | B | Within 2 s | Late | Missed | False | Median for hits |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 3/5 | 2/4 | 5/9 | 3 | 1 | 0 | 1.707 s |
| +18 dB | 3/5 | 2/4 | 5/9 | 4 | 0 | 0 | 1.684 s |
| +10 dB | 2/5 | 2/4 | 4/9 | 4 | 1 | 0 | 2.683 s |
| +4 dB | 1/5 | 2/4 | 3/9 | 2 | 4 | 0 | 1.719 s |

The loudest backing cost two on-time moves, both in A. Its median includes fewer successes. The mixes share the same nine transitions. Do not count them as new readers or infer a reliable dB cutoff for the room.

## Timing and switching

The alternating mode follows distinctive consonant positions, assigning half of each two-line चौपाई to each printed line. It estimates the duration from separated positions at the current pace. The estimate may survive an unheard line. A distinctive returning opening near the estimate can require fewer sounds. Alternatively, an aligned final phrase, an agreeing forecast and fresh continuing audio can allow a delayed move. This last case can still be fooled by a repeat. The estimate never advances during silence or across a दोहा. Manual changes reset the estimate.

A diagnostic on the original saved default windows simulated firing solely at the estimated time. All four simulated timer moves were early, by roughly 0.24, 0.35, 0.76 and 18.68 seconds. The longest error was in B, where the line contained extra राम, a gap and another sung refrain. These are counterfactual predictions, separate from the actual proposal counts. See [shadow checks](shadow.json).

The [selection fixture](routing.json) reuses the first three चौपाई in A with a +4 dB simulated room copy. In 102 samples per scenario outside ±0.8 s of handovers, the preferred source was selected 102 times in each of three scenarios. There were zero switches with a combined receiver, five with the second voice muted on the pickup and five with artificially separated inputs. This measures source selection on a tuning fixture. It cannot establish word recognition or live hardware performance.

### What happens with one audible line

For two transitions in A, I digitally muted alternating time ranges and left the natural timing in place. Each edited take lasted 56 seconds. With the **second line missing** the initial trial got 0/2 on time. The revised rule got **1/2**, with delays of 1.389 and 6.512 seconds and zero false proposals. It used the new gap rule on the first return. With the **first line missing** the trial got **0/2**, with one missed and one 12.63 seconds late, and zero false proposals. These edited samples were used to develop the rule. The recordings provide no independent test of this change.

The extra rule checks for several seconds of quiet roughly matching a line, a forecast from the audible first line and a distinctive opening with a matching vowel after the gap. With sparse matches the drop in level can help estimate the midpoint. Two intermediate versions still got 0/2. Windows varied between passes. The final rule was tested on the muted-second copy after the main replays. No sustained quiet gap after a matching first line qualified in the original trial logs or the muted-first test. Real instruments could mask the gap.

## Display and live testing

In an isolated Edge fixture, 16 accepted moves took a median 8.9 ms to save and publish, 18.6 ms to update the TV page, 33.6 ms to reach the browser's first-frame estimate and 167.0 ms to finish animating. Each time starts at the same recognition callback. The [browser measurements](tv.json) exclude acoustic recognition, HDMI and panel delay. The launcher, manual override, keyboard navigation, phone pairing in a mobile viewport, save and restart, reconnect and fullscreen checks passed with temporary state. The input selector and meters were exercised with fake devices. No new live microphone, physical phone, hall or HDMI test was performed.

## Repeat locally

The recordings, stress mixes and saved results stay on the laptop. Open **Launch V3.cmd → Rehearsals → Saved takes** and choose **K9 a** or **K9 b**. The version picker compares stored results. Click a passage to seek to its audio. Live controls in that session use a separate rehearsal position. No recordings are embedded in the release archive.

Local scripts use the existing audio environment. Run from the project root with `.venv-audio\Scripts\python.exe` followed by the path under `rehearsal/pickup`. The original takes are expected in Documents under Sound Recordings. The V2 comparison needs the extracted backup. Use a fresh output folder for a new series to preserve old logs.

- `prepare.py` decodes the originals and creates the three mix levels using the existing local backing track.
- `bench.py v3 clean light medium strong`, `bench.py duet clean group` and `bench.py v2 clean` run the comparisons. Completed takes are skipped. The original marks are estimated and unconfirmed. All new material is for tuning or stress tests.
- `missing.py` tests line loss on edited copies. `routing.py` exercises selection. `audit.py` checks the extra rules against saved windows. `results.py` aggregates the timed logs.
- `library.py` adds the originals and completed scores to the private tuning library while preserving operator edits.
- `sensitivity.py generate` caches private acoustic frames. Run `sensitivity.py` and `negative.py` to compare rules, then `bench.py sensitive clean` for real-time playback.

