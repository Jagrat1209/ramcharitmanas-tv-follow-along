# Audio results for V2

## V2.5 चौपाई endings

Timed replay with Hindi alignment on the laptop measured the following changes from the marked start of the next block. These times include inference and the 0.3 s wait for ending cues. TV refresh time is separate.

| Recording | Ending cues | Next-block cues | Within 2 s | Median delay | Slowest | False suggestions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Father · first doha, tuning with estimated marks | 3 | 1 | 3/4 | 1.179 s | 3.334 s | 0 |
| Grandmother · doha 2, evaluation | 4 | 3 | 7/7 | 0.742 s | 1.605 s | 0 |

The one late proposal used the next opening. Both marked refrains and the two marked pauses had zero false suggestions. Neither clip has a marked repeat. A completed चौपाई followed by an unexpected repeat can still advance early. The 95% rehearsal target with pause and repeat checks remains unverified. These tests used the recordings through the local replay tool. Live microphone and group performance need separate testing.

## Earlier releases

| Recording | Test | Changes within 2 seconds | False suggestions |
| --- | --- | ---: | ---: |
| Father · first doha | V2.1 replay on the tuning take, with estimated timing marks | 4/4 | 0 |
| Grandmother · doha 2 | V2.1 replay on a different reader, with timings marked before the run | 7/7 | 0 |
| Last year's group · उत्तरकाण्ड, printed page 1027 | V2.1 engine with a local excerpt added only for the test | 0/3 | 0 |
| Last year's group · उत्तरकाण्ड, printed page 1027 | V2.4 release text, with the same approximate marks | 0/3 | 0 |
| Same group clip | Speech emphasis, Vosk Hindi, and whisper.cpp Hindi, tested individually | 0/3 each | 0 each |
| Second challenge · 23.585 s | Local Hindi recognition did not establish a confident starting passage | — | — |

Grandmother's median delay was 0.94 s. The model held through the two marked pauses and the closing refrain. The first group clip includes a full refrain before दोहा ११७ (क). The three moves were never suggested. The replay places the operator at the preceding passage after a miss so each subsequent transition gets its own test. The recognizer produced no move during the refrain, and also produced no move when singing went on to the doha.

A separate timing experiment on the first group clip used two manually aligned starts and an assumed four percussion cycles per phrase. It forecast 13 of 15 later phrase starts within half a second. Fixed timing forecast 12 of 15. The experiment counted starts within the refrain too. It gave no passage labels.

The second challenge is saved locally as `second-challenge/clip.wav`. Hindi alignment returned too few reliable words to mark its starting passage. A local Whisper Small check timed out at the five-second per-window limit. Without a confident match to this edition, the clip has no passage-level score.

V2.4 missed all three marked changes on the group clip. It made no proposals, so there is no transition delay to report. The clip has one marked refrain and no marked pause or repeat. The timings were estimated from listening and have yet to be confirmed by a reader. This replay falls short of the 95% rehearsal target.

The V2.4 synthetic replay found 4/4 changes within two seconds and made zero false proposals. The 1.12 s median is simulated. The software tests also exercised Auto on the final दोहा pair and confirmed that it holds for the next श्लोक. A browser test exercised finding a late passage, jumping to it from the operator and seeing the same passage on the TV page.

The physical HDMI setup, live mic and room acoustics still need a check in the room. V2.4 offers Suggest and Auto for eligible passages across [all seven काण्ड](../TEXT%20COVERAGE.md).
