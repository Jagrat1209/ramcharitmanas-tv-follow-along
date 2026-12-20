# Event PC · steps after pulling the Ujjwal branch

Nothing new needs installing. Do the restart during a pause in the recitation.

## 1. Before updating
1. Open PowerShell in the Paath folder.
2. Run `git status`. If it lists edited files, stop and check before pulling.
3. Run `git rev-parse HEAD` and write the result down. It is the version to go back to.

## 2. Get the new code
```
git fetch origin
git switch Ujjwal
git pull
```
If this copy came from a ZIP, download the `Ujjwal` branch ZIP from GitHub and copy its files over the old ones. Keep the existing `.venv-audio` and `audio-tools` folders.

Your saved position (`position-v3.2.json`) is not touched. Paath resumes at the same passage.

## 3. Prepare the PC (once)
With the charger plugged in, double-click **Prepare PC for Paath.cmd**. Every line should say `[ok]`. Then do the four steps it prints:
1. Settings → Windows Update → **Pause updates**.
2. Turn off Battery saver / Energy saver.
3. Edge → Settings → System and performance → turn off **Efficiency mode** and **Sleeping tabs**.
4. Turn off notifications / Focus pop-ups.

## 4. Restart Paath
1. Close the black console window.
2. Double-click **Launch Paath.cmd**.
3. Check the console says: *"This PC will stay awake with the screen on while Paath runs."*
4. Press **F5** on the TV window and on the operator page.

## 5. Check
- TV top-left shows the काण्ड, top-right the दोहा number (or आगामी दोहा).
- The TV now shows **3 blocks** (previous, current, next) instead of 5. The print stays the same size on every passage. When a long छंद / श्लोक comes, the print does **not** shrink: the previous block is hidden until it passes. Want only 2? Add `?blocks=2` to the end of the TV address (for example `http://127.0.0.1:8765/tv?blocks=2`) and press Enter. The old 5-block view: `?blocks=5`.
- A thin saffron bar along the bottom of the TV shows progress through the whole book.
- **Audio controls** → select the microphone → **Test input** → choose **IndicWav2Vec · Hindi**, **Balanced**, **Predictive fallback on** → **Start Suggest** or **Start Auto**.
- While singing, the current passage colours in word by word: gold on चौपाई, cream on दोहा.
- If the mic misses words, the colour no longer sticks on one word: it keeps going at the singers' pace. At the end of a चौपाई it moves the TV on by itself (into the next चौपाई or दोहा), at most twice in a row without hearing a word. Keep **Predictive fallback on** for this.
- After a दोहा / छंद, the extra lines that are not in the book do **not** move the TV. It moves when the next चौपाई's words are heard. If it waits too long, press **→**.
- If the highlight distracts or looks wrong, untick **Highlight sung words on TV**. Moves are not affected.
- Keep someone on the arrow keys. A repeated line can make Auto move early: press **←**.

## 6. If something goes wrong
Close the console, run `git checkout <the commit you wrote down>`, then double-click **Launch Paath.cmd** again. The separate **Launch V2 Backup.cmd** is still available.
