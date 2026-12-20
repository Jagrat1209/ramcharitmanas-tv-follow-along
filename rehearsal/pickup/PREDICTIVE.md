# Predictive tracking and the TV signal

This report covers the first three modes. [Very Aggressive](TUNE.md) adds pitch tracking and uses the same independent fallback switch.

On the laptop or paired phone choose **IndicWav2Vec · Hindi** and select **Safe**, **Balanced** or **Aggressive**. Use the separate **Predictive fallback** switch before or during listening. It starts on with Balanced and stays as selected across mode changes during the session. Turning it on or off clears the old estimate and learns the pace again. It does not move the current block.

Open **Audio controls** and choose **Start Auto**. Manual remains the startup state. **Start Suggest** previews a timed change without moving the TV. Turn the switch off to require audio evidence. The timed replay screen provides the same switch for all three modes.

When the pace is reliable, the operator sees a countdown. An opening match can move the TV immediately. If the next words are missing, the first fresh processing cycle after the estimated end plus **1.2 seconds** can move one block. The margin is measured from the estimated end, which can differ from the true end.

| Lower-left TV symbol | Meaning |
|---|---|
| Green check | A passage or position was recently matched. |
| Yellow clock | Timing is being used or a predicted move just happened. Verify the new block. |
| Red exclamation | Tracking was lost or audio or the TV connection failed. Check the current block and use Previous or Next. |
| No symbol | Manual, startup, microphone test, intentional refrain hold or a manual-only passage. |

A forecast uses distinct positions in either line of a two-line चौपाई. The return can also be estimated from a previously measured pace and a newly heard half-block followed by silence. The app cannot advance endlessly from an old tempo. It needs fresh evidence to establish another turn. It holds on detected repeats, mid-line pauses, a detected refrain, stale audio or device loss. Timer moves cannot cross a दोहा, a काण्ड boundary or a manual form. A long pause can sound like a missing response. A detected repeat that arrives after the timer cannot undo a move. Keep an operator available.

## Comparing all six settings

The [paired replay](fallback-comparison.json) runs each setting on identical cached windows. The score counts changes within two seconds. The four muted-line cases reuse two transitions with opposite singers removed.

| Mode | Originals off | Originals on | Muted lines off | Muted lines on |
|---|---:|---:|---:|---:|
| Safe | 3/9 | 4/9 | 0/4 | 4/4 |
| Balanced | 5/9 | 5/9 | 1/4 | 4/4 |
| Aggressive | 5/9 | 5/9 | 1/4 | 4/4 |

No false moves occurred on these particular clips. All six scored 0/3 on the previous noisy group. This diagnostic assumes 0.5 s processing and cannot establish live accuracy. Previous release reports labelled Predictive correspond to Balanced with the switch on.

## Timed recordings

[One real-time run per clip](predictive-timed.json) using the existing marks. Timing ends when the server proposes the move. The original K9 runs started at the same cues as the [previous tests](EVENT.md). Each run can sample different parts of the audio. The replay simulates manual correction after a missed transition.

| Clip | Within 2 s | Late | Missed | False | Timed moves |
|---|---:|---:|---:|---:|---:|
| K9 A | 3/5 | 1 | 1 | 0 | 1 |
| K9 B | 2/4 | 2 | 0 | 0 | 0 |
| Previous noisy group | 0/3 | 0 | 3 | 0 | 0 |
| A with second lines muted | 2/2 | 0 | 0 | 0 | 1 |
| A with first lines muted | 2/2 | 0 | 0 | 0 | 2 |

The two originals scored 5/9 within two seconds, matching the previous Balanced pass and exceeding V2's 4/9 by one. Median correct delay was 1.793 s. The earliest move was a timer at approximately 0.50 s and the latest was 13.54 s. The 95% target remains unmet. A noisy recording can lack enough words to establish any pace.

## Controlled comparisons

[Reusing identical acoustic frames](predictive.json) with 0.5 s simulated processing, Balanced got 1/4 on the muted examples and Predictive got 4/4. The two edits cover the same two transitions, so these are four test cases, not four independent performances. The combined originals stayed at 5/9. Both modes scored 0/3 at higher speed, 3/3 at lower speed, 0/3 with echo, 2/4 with added backing and 2/3 with an inserted pause, repeated line and extra राम. The first timing rule moved during that repeat. After adding a pause check, there were no false or early moves on this set. This is tuning evidence.

The browser fixture exercises a timed move with a silent input, all three symbol colors and shapes, and returning to manual. Tests use temporary saved positions and simulated phone and TV displays. No new live singers, physical TV or live microphone session were tested.
