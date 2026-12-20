# V3.2 Event Edition

**Use Balanced in Suggest with someone on Next.** Auto remains optional. The target is 95% of eligible block changes within two seconds. Nine out of nine would be needed on these clips. No mode has demonstrated this in a live Paath.

[Setup and recovery](../../START%20HERE%20-%20Paath%20V3.md) · [Per-change results](event-results.json) · [V3.1 baselines](README.md)

## Timed playback of recordings

Each row uses the same mono 16 kHz copies of Recording.m4a (A) and Recording (3).m4a (B). These are tuning passes. The first cue is supplied, later marks are approximate by ear. Scoring starts at 6.7 and 33.7 seconds respectively. Delay runs from a marked start to the local proposal, excluding operator reaction and display. Only correct proposals enter delay statistics. The scorer can simulate a manual correction when behind. The V2.6.2 and V3.1 rows are preserved runs. Each mode has one pass, so CPU load and window placement can change close results.

| Mode | A | B | Within 2 s | Late | Missing | False | Median delay | Median analysis |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| V2.6.2 | 2/5 | 2/4 | 4/9 | 4 | 1 | 0 | 1.919 s | 499 ms |
| V3.1 default | 3/5 | 2/4 | 5/9 | 3 | 1 | 0 | 1.707 s | 415 ms |
| Safe | 3/5 | 2/4 | 5/9 | 3 | 1 | 0 | 1.643 s | 443 ms |
| Balanced before chant checks | 3/5 | 3/4 | 6/9 | 3 | 0 | 0 | 1.866 s | 396 ms |
| **Balanced shipped** | **3/5** | **2/4** | **5/9** | **3** | **1** | **0** | **1.498 s** | **422 ms** |
| Aggressive | 3/5 | 2/4 | 5/9 | 4 | 0 | 0 | 1.951 s | 399 ms |

The final Balanced pass missed the return after the हनुमत refrain on B. The initial pass caught that opening after 1.87 s using six matched sounds. The final run sampled a different part of the phrase. The tighter checks apply to shorter matches, so the difference cannot be attributed solely to the new checks. The three late changes took 2.68, 3.67 and 10.38 s. No V3.2 proposal landed within half a second. All K9 passes had zero early or false moves at the marked positions. The [previous noisy group](../past-paaths/README.md) remained **0/3**, with zero false moves in the initial V3.2 Balanced replay. Median analysis counts nonquiet windows with at least 1 ms of processing. Time gathering distinctive words still dominates many changes. Faster display alone cannot fix a missed opening.

The JSON key `event` refers to the shipped Balanced policy. The earlier pass is `balanced`. The rehearsal library keeps both runs for comparison. Choose **v3.2 balanced with chant checks** for the final policy.

## Same evidence for each decision rule

The [fixed-window check](event-grid.json) uses identical cached acoustic outputs. It assumes a 1.6 s window, 0.6 s hop and 0.5 s inference. These are separate diagnostics, excluded from the timed results. Speed, echo, inserted audio, missing lines and instrumental backing are software edits. All derivatives reuse A or B.

| Condition | Guarded | Safe | Balanced | Aggressive |
|---|---:|---:|---:|---:|
| A and B | 3/9 | 3/9 | 5/9 | 5/9 |
| Noisy group | 0/3 | 0/3 | 0/3 | 0/3 |
| Muted second lines | 0/2 | 0/2 | 1/2 | 1/2 |
| Muted first lines | 0/2 | 0/2 | 0/2 | 0/2 |
| 18% faster | 0/3 | 0/3 | 0/3 | 0/3 |
| 16% slower | 2/3 | 2/3 | 3/3 | 3/3 |
| Pause, repeat and extra राम | 2/3 | 2/3 | 2/3 | 2/3 |
| Added 70 and 180 ms echoes | 0/3 | 0/3 | 0/3 | 0/3 |
| B with backing 10 dB below pickup | 2/4 | 2/4 | 2/4 | 2/4 |

**What helped?** Holding the sung opening matcher constant, both strict and adaptive thresholds without a clock got 4/9 on A and B. Local timing raised that to 5/9, recovered one muted response and improved the slower clip from 2/3 to 3/3. Carrying the previous tempo produced no further on-time gains here. None of these comparisons produced an early or false move. Aggressive did not improve the count. These repeated tests share the same singers and marks.

**What could go wrong?** A separate challenge placed 20 reused real chant windows at 5,692 eligible book positions, one window per position with simulated near-end progress. The [first rule](event-holds-before.json) gave six false Balanced moves. Requiring opening sounds for weak matches and vowel agreement for very short returns reduced that to [zero on the same challenge](event-holds.json). Safe also gave zero. Aggressive gave ten. This is a tuning check on reused audio. It cannot establish the false-move rate per hour.

Balanced and Aggressive require distinct local sound matches to estimate pace. Only accepted consecutive two-line चौपाई can pass a tempo estimate to the next block. A repeat, long pause, lost input, chant hold or manual correction clears the estimate. The clock can make a returning voice easier to recognize. Silence alone cannot authorize a move. The one successful return after a muted second line is limited evidence. No ending prediction is permitted across a दोहा. A later passage matching at two progressing locations can be offered for explicit confirmation. Auto never skips directly to it.

## Equipment and live status

In the [simulated input test](event-routes.json), the combined receiver with a room fallback got 2/2 on time. Muting the pickup during alternate lines forced 37 of 80 windows onto the room feed and yielded 0/2 on time, one late and one missing. Splitting the clip between simulated independent receivers produced two late moves and 0/2 on time. There were zero false moves. Switching inputs can lose useful acoustic context. Use the combined receiver as Main.

A contains effectively duplicated stereo channels. B is mono. Both clip mics on this receiver supply one selectable signal. The built-in room mic supplies another. A separate third Windows input is optional. The selector listens to all configured devices and decodes one at a time. It cannot recover two independent channels from a mixed receiver. In earlier simulated backing trials V3.1 fell from 5/9 clean to 3/9 with backing only 4 dB down. Actual K9 noise rejection and timing in the hall remain unmeasured.

No new live singing, hardware microphone, physical phone, HDMI panel or hall test was performed. Browser checks use temporary positions, simulated inputs and phone-sized windows. All controls use the same local Windows server. The phone does not transmit audio.

## Fixtures and display

The [16 synthetic moves](tv32.json) in Edge took a median 8 ms to save and publish, 16 ms to change the page, 34 ms to reach the next browser frame and 167 ms to finish the transition. Each time starts at the same recognition callback. The slowest frame took 48 ms. This excludes singing, decoding and physical panel latency. The display test covers jumps, manual correction, keyboard focus, pairing, offline recovery, restart, fullscreen and reduced motion.

Ideal phonetic fixtures sampled 108 eligible positions across seven काण्ड for each event mode. The tests include repeats, pronunciation variants, extra राम, refrain holds, manual-only forms, confirmation of a suggested skip, interrupted input and stale commands. Headless browser fixtures paired a phone-sized page by PIN and exercised three simulated input meters, live mode changes in both directions and stopping from the phone. These checks establish behavior on controlled inputs.

## Reproducing the tests

On the development laptop, run the scripts from the project root with the audio environment. The release ZIP excludes private recordings, derived audio, model weights and acoustic caches.

- `rehearsal/pickup/bench.py event clean` scores the two K9 takes in real time. Existing completed logs are preserved. The browser can run a new pass under **Rehearsals → Saved takes → Run timed replay → Balanced**.
- `event_compare.py`, `event_holds.py` and `event_routes.py` use the existing acoustic cache in that same directory. `event_results.py` extracts timing from completed logs. `library.py` imports the finished runs beside the two local tuning takes without replacing edited marks.
- `tests/test_event.py` checks artificial phonetic evidence, timing and operator commands. The browser fixture in `tests/display.cjs` uses separate temporary servers with `--pickups` and `--controls`.
