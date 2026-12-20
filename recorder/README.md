# Paath Recorder

Double-click [Paath Recorder.cmd](../Paath%20Recorder.cmd). Keep its console and browser tab open while recording. It runs on this laptop and has no link to the live Paath position. No recording begins until you press a button.

1. **Set up the two feeds.** Clip one K9 on a lead singer in each group. Plug in their shared receiver. Put the laptop near the loudspeaker where it can pick up both groups and the instruments. Let everyone know you are recording. Click **Refresh** and select **Microphone (USB2.0 Device)** for K9 and **Microphone Array** for the laptop. If only one feed is available you can explicitly record one input.
2. **Test levels** is optional and saves nothing. Check the meters while the groups warm up, then stop the test.
3. **Start recording** once for the whole Paath. The [three-page reading sheet](../output/pdf/Sundarkand.pdf) runs from “मसक समान रूप कपि धरी” through दोहा ६ on pages ७१८–७२०. Let the groups alternate in their usual way. They can include राम, जयकार, repetitions and मंगल भवन whenever customary. No claps, fixed turns or staged breaks are needed. The operator can use the arrow keys or leave the recorder running while singers use the sheet. Choose **Stop & review** when finished.
4. **Listen and add notes.** Each recorded input has its own player. The requested reading is kept with your take. Record who sang, the actual background sound, what changed and any issues. Include partial takes. For example, “Only one singer after दोहा ५. Bells throughout. We stopped before दोहा ६.”
5. **Submit take locally** marks it ready on this computer. Leave **Make three background copies** checked to add simulated sound from past Paaths after recording. Nothing is sent. Reopen it in **Saved takes** to update notes. For another attempt choose **New take**. No need to complete every reading.

For another section, select **Your own passage** and note its starting words or page. One continuous recording is enough.

## Simulated backgrounds

Record the singers normally without playing any backing audio. Choose the sound that was actually in the room under **Take notes**. The checkbox defaults on unless you select an option with instruments. You can change it before submitting. The original is saved first. If a copy fails, you can reopen the original and try again.

Under **Listen back**, switch between **Original**, **Light**, **Medium** and **Strong**. Each level mixes the same rhythmic track into both recordings, with a level calculated for each input. The foreground exceeds the added background by 18, 10 or 4 dB respectively, averaged over the whole recording. These numbers include any existing room noise in the foreground. The mix does not follow the singers’ tempo.

All generated files are 16 kHz mono WAVs under the take’s **simulated** subfolder. The original 48 kHz WAVs, notes and cue times stay separate. Each minute adds about 11 MiB of copies for two inputs. The [background source and test notes](../rehearsal/background/README.md) explain the limitations. Count the original take once in any rehearsal assessment.

## Files and limits

The [Guided recordings folder](../test%20data/Guided%20recordings/) gets a unique subfolder per attempt. Each contains `take.json` with the expected text, notes, input names, quality checks, status and any manual navigation times. These times describe prompt changes. They are not verified singing boundaries. Selected tracks are 48 kHz, 16-bit mono `k9.wav` and `room.wav`. Each minute of paired audio takes about 11 MiB. One take lasts at most an hour.

The recorder uses timestamps from both devices, compensates for clock drift and pads gaps. Hardware and acoustic delay may remain. Compare the first sung phrase on both tracks to check. The two K9 transmitters share one receiver channel. USB loss, a silent transmitter and an unplugged receiver can have different effects. Check both players even if no warning appears.

The app saves a draft when recording stops. Stop explicitly before closing the console or unplugging a mic. If the page disappears, the recorder tries to stop immediately and has a 90-second disconnect timeout. A forced shutdown may leave partial audio and an interrupted entry. Start a new take after reconnecting. Use the project audio environment and a WASAPI input accepting mono at 48 kHz.

## Checks

Run `& '.\Paath Recorder.cmd' --check` in PowerShell to check the launcher and enumerate devices without capturing sound. The Python tests in `tests/test_recorder.py` and Edge test in `tests/recorder.cjs` use disposable folders and generated audio. The browser check needs Playwright on the Node module path.
