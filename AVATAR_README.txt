SkyDost RC44 (alpha) — avatar acceptance notes
Note: the sequence below was written for an earlier avatar edition and is
kept as an acceptance checklist. Current release is RC44; README.md is the
source of truth for setup, settings and limitations.


Exit the old SkyDost fully. Extract this entire ZIP to a new folder.
Use the same Windows account. Run INSTALL_SKYDOST.bat once. The original
installer starts SkyDost automatically. Use START_SKYDOST.bat on future
launches after quitting the running instance. No extension reload is needed.

Only src/skydost/ui.py was replaced. Added src/skydost/avatar.py,
src/skydost/assets/sky-parts.png, tests/avatar_checks.py and these notes.
The original icon remains the application icon. The new animated mascot
uses separate head and hoodie artwork. The always-on-top avatar replaces
the panel and its optional topmost switch. Saved preferences are untouched.
Older panel instructions are superseded by this file and README.md.

Laptop acceptance sequence
1. Start once. Check the top centre of the primary work area. Only the
   floating figure and dark SkyDost / Rest plate should appear. Look at
   the hoodie lettering. Watch at least seven seconds. Only the head moves.
2. Drag the figure to either side. Release. It should stay there until moved
   or restarted. Check the plate over both a light and a dark background.
3. Click once. Wait for the double-click interval. Confirm an input box
   opens below the avatar. Click again to hide. Near the bottom it may open
   above. No fixed Send, Mic, Stop or panel controls should be visible.
4. Open the box, type "open notepad" and press Enter. Look for the laptop,
   key presses, nodding and "SkyDost is Working.........", then Rest.
   Type "Java ante enti", then "pointer test". Verify Rest after each.
   Very short commands may finish before a complete nod is visible.
5. Double-click. Check Listening, then say "What is Java?" and observe
   Working and Rest. Double-click again and stay silent to check a failed
   recording returns to Rest. Use the existing voice configuration.
6. In an approved test chat, ask for a draft. If the app can verify it,
   confirm the approval question stays visible with the avatar at Rest.
   Reply "no". Do not approve a real send for this test. Questions persist
   until answered or dismissed. Other replies fade after nine seconds.
7. During a longer task right-click and select Stop. The avatar stays at
   Rest. Submit another command. Repeat and press Esc twice within a second.
   Stop does not undo actions already performed or remove drafts.
8. Right-click. Check exactly Stop, Export log, Settings and Quit.
   Export log should save the diagnostic file and select it in Explorer.
   Check Settings opens, then close it without changing any credentials.
9. Choose Quit, confirm the avatar disappears and the instance exits.
   Run START_SKYDOST.bat. The avatar should return to the top centre.

Offline evidence only
358/358 existing regression assertions across ten independent sections.
94/94 existing offline test functions. 22/22 messaging runs across 11
simulated surfaces using typed commands and injected voice transcripts.
Both desktop scenarios passed with 27 simulated clicks per mode. DOM
stub checks passed. The ten additional avatar tests use simulated Tk
widgets with a real runner, a test dispatcher and rendered Pillow frames.
They check menu callback routing, not Windows Explorer or actual dialogs.
Run from the extracted folder after installation in Command Prompt:
set PYTHONPATH=%CD%\src
.venv\Scripts\python.exe tests\avatar_checks.py

No Windows laptop, actual microphone, DPI, frame rate, physical pointer,
foreground behavior, delivery or live accounts were verified. The RC44
engine and its limitations in README.md apply. Initial installation
can show a console. Normal launch uses pythonw. The avatar is about 110
pixels high excluding the plate. Windows colour-key transparency may show
a slight edge at some scaling settings.
