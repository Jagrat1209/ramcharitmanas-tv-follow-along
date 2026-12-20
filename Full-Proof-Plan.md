# Full Proof Plan

## Ramcharitmanas TV follow-along for 19–20 December 2026

The TV should let someone walk into the room, recognize where the Paath is, and join the recitation. A Windows laptop connected over HDMI will run the display. Jagrat will usually advance the text and can hand the controls to a trusted family member. The manual version comes first. Live microphone sync is a separate trial after the manual version is ready.

## 1. Build the sample version first

Use a short, curated sample with the cases below. The sample uses selected verses and simulated page transitions. Its purpose is to settle how the display and controls behave before doing the full-book conversion.

| Sample case | Expected behavior |
| --- | --- |
| Ordinary चौपाई | One press of **Next** advances by one complete चौपाई. **Previous** reverses that step. |
| चौपाई wrapped onto two TV lines | Both lines highlight and advance together. |
| Two-line दोहा and numbered variants, such as १० (क) and १० (ख) | Each complete दोहा is one step. Its suffix stays visible so both entries remain distinct. |
| सोरठा, short श्लोक and opening invocations | Each complete passage gets its own position and a visible verse-form label. |
| Long छंद or श्लोक | Compare the whole passage with a split at a recitation break. Start with the whole passage. Split a specific long item only if it becomes hard to read from the back of the room. |
| Verse continued on the next printed page | Keep it as one step and show both printed page numbers. Jumping from either page should reach the same verse. |
| Same opening words in different places | Identify positions by their place in the book. Include surrounding text in the jump list so the operator can choose the right one. |
| Kāṇḍ transition | The header changes when the active verse enters the next kāṇḍ. The adjacent verses still show the correct reading order. |
| Commentary, illustrations and headings | Preserve useful location labels and move straight to the next recited passage. |
| Beginning and end | Disable movement past either boundary. Keep the final passage visible until the operator chooses another position. |

### TV and laptop behavior

The TV shows **previous, current and next**. The current passage gets the strongest highlight and the largest type. A label and consistent color mark the verse form regardless of its position. Start with **teal for चौपाई**, **indigo for दोहा**, and **plum for other forms**. The label still names the exact form, such as सोरठा, श्लोक or छंद. Keep the kāṇḍ and printed page visible. Check all three verse colors and the active highlight from the furthest seat.

The laptop has large **Previous** and **Next** buttons, Left and Right arrow shortcuts, and a **Jump** control. Jump opens a list of passages on the selected printed page so the operator can choose the exact verse. Arrow shortcuts should leave text inputs and selectors alone. Holding down an arrow should advance once until the key is released. The TV remains in place during pauses, repeated recitation and reader handovers.

Connect the TV over HDMI and use **Windows + P → Extend**. Keep the controls on the laptop, then move the display window to the TV and make it full screen. [Microsoft’s guide to multiple displays](https://support.microsoft.com/en-us/windows/hardware/display-graphics/how-to-use-multiple-monitors-in-windows)

## 2. Build the offline manual app

| Part | Implementation |
| --- | --- |
| Launch | A single Windows launcher starts a small local Python server and opens the operator page in the browser. Serve the pages from `127.0.0.1` and bundle the assets so the app works with Wi-Fi off. |
| Two views | The operator page changes the position. A separate full-screen TV page reads the latest state and refreshes when the position changes. Both use the same passage list. |
| Passage data | Give each passage a stable ID. Record reading order, kāṇḍ, verse form, any printed verse number or suffix, printed page range, and display content. Track the PDF page index separately. If a long passage is split for display, keep the parts linked to the same verse ID. |
| Recovery | Save the active passage after each move using a temporary file and atomic replacement. Reload that saved position when the app starts. If the TV briefly disconnects from the app, hold the last rendered passage and show the connection status on the laptop. |
| Controls | Keep each **Next** step reversible through **Previous**. Let the operator jump directly to a known page and passage if several verses have gone by. Show the intended destination before jumping. |

Start by wiring the sample through the same controls and save logic that the finished app will use. That lets us validate the offline setup, navigation and recovery on the actual laptop while text conversion is still in progress.

## 3. Convert the uploaded edition after the sample works

Use `81_Ramcharitmanas.pdf` as the source of truth. It has 1,055 PDF pages. In the inspected pages, the edition prints recited text in bold and commentary in regular type. Its embedded Chanakya fonts produce garbled text with ordinary Unicode extraction. A font scan of PDF pages 16–1,050 found both font variants on 1,028 pages. Specifically check PDF pages 341, 617, 679, 711, 769, 903 and 1,047, which have bold text without the regular Chanakya font, as well as any pages outside the scanned range that the family recites. These are PDF page indices for conversion, distinct from the printed page numbers shown on the TV.

1. Extract font and position information from the PDF. Group the glyphs into candidate verse lines, then compare the results against the page images. Start with a few pages that include commentary, a छंद, neighboring दोहा suffixes and a kāṇḍ transition.
2. Try converting the Chanakya glyphs to Unicode on those sample pages. Compare the output against the rendered edition for conjuncts, vowel marks, punctuation and verse numbers. If the conversion needs more work, render high-resolution crops of the verified verse lines for manual mode. The crop approach preserves the edition’s print. Large or wrapped passages may require slicing at a natural break to fit the TV. Keep the same passage IDs so verified text can be added later for search and audio matching.
3. Expand in reading order across all seven kāṇḍs. Build a page-to-passage index from the printed headers. Merge passages that cross pages. Mark any passages whose grouping, number, or classification is uncertain for review against the source.
4. Check complete PDF page coverage for the intended recital range. Review all flagged entries, each kāṇḍ transition, the first and last recited passages, and representative pages throughout. Compare jump results with the printed book. Confirm with the family where their Paath starts and ends if those points differ from the book’s main sequence.

If only part of the book is verified by Friday, label the covered range in the operator view. For the rest of the Paath, keep the original PDF open on the laptop as a fallback. Move its window to the TV and zoom to the recited lines when the indexed range ends. The sample still gives us a way to settle the design before expanding the text.

## 4. Rehearse and freeze the event build

| Target | Exit check |
| --- | --- |
| **12–13 December** | Show the color-coded sample on the actual TV. Confirm legibility and decide where long passages should advance. |
| **14–15 December** | Manual sample runs with Wi-Fi off. Test Next, Previous, page jump, holding an arrow, switching operators, and closing and reopening both views. |
| **16–17 December** | Expand coverage and verify the page index. Test missed clicks, page breaks and kāṇḍ transitions on the actual TV. |
| **Friday, 18 December** | Run the rehearsal, fix any blocking issues, and freeze a known-good copy of the manual build with its data. Keep the original PDF ready. |
| **19–20 December** | Open the manual app at the correct passage. Keep the laptop on mains power and check the TV and laptop sleep settings against the overnight schedule. Give each operator the two arrow keys, the page jump, and the restart procedure. |

Use the actual HDMI cable, power supply and TV settings for the rehearsal. Run a 30–60 minute session with two readers and at least one operator handover. Have the second operator correct an intentional wrong position using the book, then restart the app to confirm the saved position. Try disconnecting and reconnecting HDMI and check that the TV view is easy to restore. If time permits, leave the setup idle for a few hours to catch sleep settings before the event.

## 5. Trial audio sync after manual acceptance

1. Check whether the wireless receiver or speaker has an **output** that can feed a Windows-compatible audio input. The AUX label by itself leaves the direction unclear. Ask for the model or a port photo when it is time to test. A separate mic near the reader is the fallback if the existing audio setup has no usable feed. Test the input in Windows with both the wired and wireless readers before trying recognition. [Microsoft’s guide to testing microphones](https://support.microsoft.com/en-us/windows/hardware/drivers/how-to-set-up-and-test-microphones-in-windows)
2. Use a short rehearsal recording of two readers, pauses, usual background sound and a mic handover. Compare the audio against a manually marked sequence of verses. Use verified Unicode verse text and start by recognizing only the current passage and the few immediately ahead. This lets the app recover from brief noise while reducing the chance that repeated words cause a distant jump.
3. Run recognition in **suggestion mode** first. It proposes moves on the laptop while the TV follows manual controls. Measure correct advances, delay, and false moves during pauses, mic handovers and repeated lines. Before enabling automatic advancement, aim for at least 95% correct transitions within two seconds in the rehearsal, with zero false advances during pauses and zero distant jumps. Treat those numbers as a proposed test target.
4. Give the operator a clearly visible **Manual / Auto** switch. On silence or low confidence, hold the current passage. A manual correction takes priority immediately and resets the audio tracker to that location. If the mic drops or the trial misses the target, use the frozen manual build for the event.
