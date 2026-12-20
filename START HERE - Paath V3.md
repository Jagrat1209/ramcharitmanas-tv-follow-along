# Paath V3.2 · Start here

**Keep an operator on the arrow keys.** Use **IndicWav2Vec · Hindi → Balanced → Predictive fallback on → Start Auto** for timed moves. To follow changes in pitch as well as words, choose **Very Aggressive**. Start with **Start Suggest** to check the suggestions yourself. [Melody tracking and results](rehearsal/pickup/TUNE.md) · [TV symbols and timed tests](rehearsal/pickup/PREDICTIVE.md)

## Two singers and the room

For paired microphones, a normal input change now keeps the measured pace and drops the old words and pitch. A lost device or manual correction still resets tracking. In **Start Suggest** with **Very Aggressive** and **Predictive fallback** on, a quiet first singer and loud USB response can produce an estimated suggestion after two similar operator changes. Check it before accepting. This volume cue cannot move the TV in Auto.

To save a separate tuning session, start live listening with the USB and room microphones, then run `& '.\.venv-audio\Scripts\python.exe' .\record_live.py` in PowerShell in this folder. It saves local WAVs in hourly sections under `test data\Live Paath`. Run **Stop recording.cmd** in that session folder to finish, or stop listening in Paath. Display timestamps are approximate and need review by ear. Regular Auto and Suggest sessions do not save audio on their own.

On the laptop or paired phone, use **Recognition model** above **Audio controls**. Choose **Safe**, **Balanced**, **Aggressive** or **Very Aggressive**. Turn **Predictive fallback** on to move 1.2 s after the estimated end when the next opening is missed. Turn it off to require audio evidence. Model selection is shared for the current session. It leaves the microphones off until you start listening. You can change the tracking mode while listening. Use **Stop audio** before changing models.

**Whisper Base** and **Whisper Small** start on the laptop automatically when selected for listening. Both are experimental for singing. To compare on an existing recording, open **Rehearsals**, choose a saved take, then select the model under **Run timed replay**. Keep the TV in manual control during a live event if recognition is unreliable.

1. Clip one K9 to each singer. Connect the shared receiver. Open **Audio controls** on the laptop and click **Refresh inputs**.
2. Set **Main input on laptop** to the USB receiver. Choose **Built-in laptop mic** under **Room microphone**. Keep **Second receiver** off unless Windows lists another physical receiver. Use the standard Windows inputs for this combination.
3. Click **Test input**. Have each singer sing a line separately, then let the room respond. Both singers should move the Main meter. Check that Room also moves. The selected source feeds recognition. A lost input is flagged. If an input fails to open, stop, refresh and check the selection.
4. Click **Start Auto** for automatic moves or **Start Suggest** for operator control. Press **→** to move. **←** corrects a move. Use **Manual** to stop. For a test of automatic control, use the separate rehearsal session from **Launch V3.cmd**.
5. To compare the recordings, open **Rehearsals → Saved takes** and select **K9 a** or **K9 b**. Use **Compare saved runs** to switch between versions. Click a row to listen around a change. The trial and the default are available under **Run timed replay**. Only the default contributes to the release comparison.

## Live Paath

1. Connect the TV by HDMI. Choose **Windows + P → Extend**. Start [Launch Paath.cmd](Launch%20Paath.cmd) and keep its console open.
2. Click **Open TV display**, move that window to the TV, and double-click for fullscreen. Click the reading area before using keyboard shortcuts.
3. Confirm the saved block. The first V3.2 launch copies the most recent version available, starting with V3.1, then V3.0 and earlier versions. Subsequent moves save to `position-v3.2.json`. A restart opens in Manual.
4. Use **← / →** for the previous or next printed block. Use **↑ / ↓** for the previous or next दोहा, including numbered variants. The laptop and TV both accept these keys. Use **Quick jump** for a काण्ड or number and **Jump to a passage** for a page preview.
5. To share control, connect the phone to the same private Wi-Fi, expand **Phone controls** on the laptop, enable pairing, scan the QR and enter the PIN. Phone, laptop and TV use the same position. Manual corrections clear old audio immediately.

## Singing

Expand **Audio controls** on either the laptop or paired phone. Both operate the same laptop microphones. To change devices, stop listening first. Keep recordings and practice on the laptop. Select the Windows input, try **Test input**, then choose **Start Suggest** to listen without moving the TV. The bar estimates the last recognizable part of the चौपाई. Wait for a suggested next passage even if the bar fills. It can go back on repeats or disappear when sound is unclear. Tap **Show on TV** to accept a suggestion. If the system finds a passage two or three blocks ahead, check the preview before accepting. Only you can authorize that skip. **Next** always advances a single block.

- **Predictive fallback** works with all four tracking modes and uses the current pace for a missed response. On the TV, a green check means matched, a yellow clock means estimated, and a red exclamation means check the passage or the connection. A prolonged pause can fool the timer. Keep Previous and Next available.
- **Safe** uses stronger matching thresholds. **Balanced** uses the sung words, line progress and recent pace. A missed response can shorten the opening needed on the returning line.
- **Aggressive** also tries earlier endings between two चौपाई. This can advance too soon on repeats. Use Suggest to check it.
- **Very Aggressive** listens for melodic changes between two चौपाई even when the next words are unclear. The TV shows yellow for a melody estimate. Check the passage if singers repeat a line or a pitched instrument is loud. Turning off **Predictive fallback** leaves melody detection on.
- While listening, tap any of the four modes on either device. Switching modes keeps your **Predictive fallback** setting. Toggling it clears the current estimate. **Use Auto** enables automatic moves. **Use Suggest** returns control to the operator. **Stop audio** stops the laptop microphones. The previous and next buttons stay available.
- **Hindi audio alignment** waits for evidence of the next opening. Use this for pauses, handovers and repeated lines.
- **Hindi · more sensitive (trial)** accepts weaker matches to the next block. It can recover words that the default misses. A recorded chant caused false matches at two other book positions in a diagnostic. Use **Start Suggest** first and check the proposed block. In **Start Auto**, a false match can move the TV.
- **Hindi · alternating singers (trial)** estimates the return from the words heard in either line of a two-line चौपाई. The expected time can shorten the opening required. A strongly matched ending can advance when the estimate agrees and audio continues. An unexpected repeat can still fool it. It holds in silence. Timing resets on corrections and stays off across a दोहा.
- **Hindi · early चौपाई endings (trial)** can anticipate a move between two चौपाई when it has followed the final phrase and the input continues. It can still move too early if singers repeat a completed passage, add राम, or someone else starts speaking. Choose this only for rehearsed, steady singing.
- **Start Auto** lets the selected recognizer move one eligible block. Use **Previous** to undo a move or **Manual** to stop listening. Use manual controls for श्लोक, सोरठा, छंद and all other unsupported forms. All Hindi modes wait for a match into and out of a दोहा. Keep the दोहा on screen during जयकार or मंगल भवन.

## Rehearse and recover

The two existing K9 takes and the previous Paath recordings are available in the rehearsal library. Replaying them does not move the live position.

For previous Paaths, open [Launch V3.cmd](Launch%20V3.cmd) → **Rehearsals** → **Saved takes**. Choose a **Past Paath** entry and click **Open**. Click a result to seek, then play the audio. The 12 local entries have approximate listening marks and V3 results. Changes to the marks save as separate revisions.

[Launch V3.cmd](Launch%20V3.cmd) opens the first-doha demo. Choose **Live controls** and **Open TV display** in that session. Playback and practice use a separate rehearsal position. Choose **First doha · Selected model** under **Practice without a microphone** to exercise recognition. The highlighted demo and **Match known playback** reuse timing or audio references.

If the TV loses contact, it keeps its last block. Reopen the display from the correct session. Restart with the same launcher to resume. For the previous version on this laptop, [Launch V2 Backup.cmd](Launch%20V2%20Backup.cmd) runs the preserved event app and [Launch V2.cmd](Launch%20V2.cmd) runs the V2 rehearsal. The backup has its own position copied from V2 at upgrade. Check the page before switching versions.

[Measured V3 results](rehearsal/V3-results.md) · [Microphone setup](MIC%20SETUP%20-%20Paath%20V2.md) · [Full guide](README.md)
