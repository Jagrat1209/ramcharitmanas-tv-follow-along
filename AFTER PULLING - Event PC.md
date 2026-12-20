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
- **Whole line mode**: tick **Whole line instead of words** to colour the full line being sung (half a दोहा / चौपाई) instead of word by word.
- The operator page (under the highlight switches) now shows **how much is being detected**: % of lines and words heard since Paath started, how the TV moved (heard words / pace or singer change / operator / corrected back), the singer-change status and how many training clips are saved.
- **Singer change**: the app learns whether it can tell your two singers apart. It shows *learning* → *checking (x/y right)* → *in use*. Only when it is *in use* does a change of singer move the colour to line 2, or (after line 2) move the TV on. It never moves out of a दोहा.
- Keep someone on the arrow keys. A repeated line can make Auto move early: press **←**.

## 6. Training clips (saved automatically)
While Suggest or Auto listens, every passage is saved as a small audio clip with its correct text in `training-data/<date>_<pc>/` (about 1 MB per minute of singing, ~1 GB for 24 h). Nothing to do during the Paath. To turn it off, close Paath, run `set PAATH_TRAINING_CLIPS=0` in that console, then start Paath from the same console.

After the Paath (or at a break), send them through Git in parts, one folder at a time:
```
git add training-data
git commit -m "Training clips from the Paath"
git push origin Ujjwal
```
If the push is too big, add and push one `clips` folder at a time.

## 7. If something goes wrong
Close the console, run `git checkout <the commit you wrote down>`, then double-click **Launch Paath.cmd** again. The separate **Launch V2 Backup.cmd** is still available.
