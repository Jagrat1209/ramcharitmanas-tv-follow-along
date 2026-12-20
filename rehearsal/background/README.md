# Simulated background copies

Fresh clones use a repeatable synthetic drum and metallic beat for background tests. The original laptop uses the local backing described below when present. Check the backing method in each mix's metadata before comparing results.

The [recorder](../../recorder/README.md) can make these after you submit a take. Sing without instruments. Note any real background sound you hear. Leave **Make three background copies** selected.

[Listen to the backing track](percussion.wav). It combines 180.8 seconds of sound derived from earlier local clips z0, z3, f5 and the original previous-year group. [Source details and hashes](percussion.json) identify the exact files. A time-frequency mask emphasizes drum hits and metallic clinks. Attenuation across the speech band reduces the old singing, and noise with randomized phase approximates the original low-level room spectrum. Some vocals can remain. The backing changes neither tempo nor key to match the new take.

[background.py](../../recorder/background.py) generates the backing file with the project Python environment when run directly. Each take gets a deterministic starting offset, shared by both feeds. Scaling uses each complete input’s RMS including pauses, claps and existing noise. The original signal has the same gain across the three copies for a given mic. A common peak limit prevents clipping. The generated files are 16 kHz mono 16-bit PCM, suitable for local replay. The source files remain unchanged.

## Check on previously recorded reader A

| File | Measured input over added sound | Duration |
|---|---:|---:|
| [Light](sample/simulated/reader-light.wav) | 18 dB | 101.48 s |
| [Medium](sample/simulated/reader-medium.wav) | 10 dB | 101.48 s |
| [Strong](sample/simulated/reader-strong.wav) | 4 dB | 101.48 s |

The [medium replay](sample/medium.jsonl) used V3 default at playback speed, with the original estimated cue times. All four proposals arrived within two seconds, with zero false advances. The median was 1.292 s and the slowest was 1.492 s. None arrived within 0.5 s. This is a single modified solo recording. It adds no independent evidence toward the 95% live rehearsal benchmark. The light and strong examples were checked for amplitude, duration and clipping only.

All generated variants share a parent ID in [mix.json](sample/simulated/mix.json). Keep them in the stress set. A physical room may have different microphone bleed, speaker distortion, instrument timing and background voices. No new live microphone or instrument test was made here.
