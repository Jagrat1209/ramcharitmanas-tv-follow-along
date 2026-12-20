# Very Aggressive · listening for a sung return

On the laptop or paired phone choose **IndicWav2Vec · Hindi → Very Aggressive → Start Suggest**. The laptop still captures the sound. Check the proposed passage before switching to **Use Auto**. A yellow clock with **Melody** on the operator screen means the app used the tune. If the display runs ahead, use **Previous**. Backward corrections remain manual.

## What can trigger a move

The incoming K9 and room microphones are metered separately. The app selects a single stream for the recognizer. The two K9 transmitters arrived on a shared receiver with nearly identical left and right audio. The app has no reliable way to isolate the singers from this recording.

Very Aggressive keeps Aggressive's word rules. It also measures pitch roughly every 40 ms on short overlapping samples. The comparison uses the relative rise and fall of the notes so the next singer can sing in another key. It does not require a prerecorded version of the tune.

For a two-line चौपाई followed by another चौपाई in the same काण्ड, any of these can add a yellow suggestion or a single forward move.

- **A partial opening and a change in tune** can recover a missing first consonant. The short sound sequence must distinguish the next passage from nearby text and familiar chants.
- **A sung return near the expected end** can replace unclear words. The tracker needs at least 84% progress, a pace estimate, a short separation and sustained notes with a register change or a falling cadence and matching return.
- **Two similar melodic endings** can work without decoded words after a previous block established the pace. The endings must be separated by about one line at that pace. This route was demonstrated on synthetic pitches.

**Predictive fallback** remains independent. With it off, the above cues still work. With it on, a separate timer can cover a missing line after a supported estimate plus 1.2 seconds. Detected pauses, repeats and refrains can cancel a prediction. A singer repeating a melody or a pitched instrument can still fool the detector. A new position clears the recorded pattern. Only text matching can move across a दोहा boundary, and unsupported forms remain manual.

## Timing and evidence

### Timed replay of the two original K9 recordings

The same nine hand-marked changes are used throughout. The median is measured from the marked change to the proposal among correct moves. The runs used separate clocks. The earlier Aggressive run had timed fallback off. Other local checks ran during part of the new replay, so processing load and sampling times differ. [Per-change results](tune-timed.json)

| Setting | Within 2 s | Late | Missed completely | False moves | Median delay | Longest correct delay |
|---|---:|---:|---:|---:|---:|---:|
| V2 | 4/9 | 4 | 1 | 0 | 1.92 s | 12.59 s |
| Aggressive | 5/9 | 4 | 0 | 0 | 1.95 s | 9.32 s |
| Very Aggressive with fallback | 6/9 | 3 | 0 | 0 | 1.56 s | 4.19 s |

Very Aggressive caught 3/5 on take A and 3/4 on take B within two seconds. It made no early moves. Words and endings won seven decisions, and the fallback timer won two. No pitch cue won the race in this run. The first development pass on an earlier, less guarded build scored 7/9, also with no pitch cues. A subsequent stress test exposed an early move on an extra राम, so the final build requires stronger evidence at the end of the line.

The noisy previous-year group recording scored **0/3**, with three misses and zero false moves. The 95% rehearsal benchmark remains unmet. The best K9 delay was 0.538 s, and none reached 0.3–0.5 s. Median model processing alone took 590 ms in this run. [Prior browser measurements](tv32.json) put the median first frame around 34 ms after a simulated control action. These separate measurements do not give physical microphone-to-TV latency.

### Isolating the value of melody

[Identical audio windows](tune-comparison.json) every 0.6 s with 0.5 s simulated processing gave Aggressive 5/9 and Very Aggressive 6/9, both with and without fallback. On A the pitch return at 40.25 s was already covered by another cue in Aggressive. On B a pitch change and partial opening at 84 s added one timely catch at 1.60 s delay. Window timing is fixed for comparison. The stored recognizer output cannot show the effect of the new faint-input gate.

[Masked words experiment](tune-masked.json) uses the six eligible चौपाई changes. We supplied the correct expected end and 92% progress, disabled fallback and removed all decoded words. Very Aggressive detected **3/6** at original levels and **2/6** after reducing each excerpt to about 55 RMS on a 16-bit scale. Aggressive detected 0/6 in each condition. No cue preceded the mark. This deliberately favorable test isolates pitch detection. It does not measure how often the system can acquire that pace or progress by itself. Turning down a recording also turns down its noise.

### Modified audio and checks

In the fixed-window comparison with fallback on, both modes got 4/4 on muted alternating lines, 2/4 with simulated backing, 2/3 with a pause, repetition and extra राम, 3/3 at lower speed, 0/3 at higher speed and 0/3 with echo. No false or early moves were observed on these edits in the final run. The four muted tests reuse two transitions. Both modes held on 30 recorded chant windows tested at one unrelated location with a synthetic near-end estimate.

Synthetic tests covered low-level pitch, transposed melodic phrases, a steady tone, noise bursts, silence, repeats, holds and manual boundaries. Text fixtures sampled all seven काण्ड. A browser test used simulated inputs and phone and TV views. No new live microphone, singer, physical phone or TV test was performed. All scores are tuning results on material used in development.

Run `bench.py tune clean group` in the audio environment for the timed replay. Completed logs are reused. Run `tune_compare.py` for cached frames, `tune_compare.py --masked` for the pitch-only diagnostic and `tune_compare.py --timed` for the timing summary. The replay tools need local audio, marked clips and model files. The archive omits personal recordings and live positions.

