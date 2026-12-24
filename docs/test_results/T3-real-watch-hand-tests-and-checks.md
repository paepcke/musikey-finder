# T3: The real watch, by hand, and the preflight checks

**Question.** Does the app work on the real Apple Watch SE 3 with its own microphone, at what distance and level, and under what conditions can
the unattended runner (T4) start the app by itself?

**Condition.** Watch. Apple Watch SE 3 (watchOS 27.3), app build with the hidden-layer model, sparky's speaker at macOS output volume 82.

## T3a: Minuet in G major, by hand (2026-12-18)

Piece: Minuet in G major, https://www.youtube.com/watch?v=icZob9-1MDw. A quiet recording: YouTube "Stats for nerds" showed content loudness
-21.6 dB against a -14.0 dB target, and YouTube does not boost it. Reference key G major (Andreas). Logs: `tools/data/watch_logs/`; the 20:22 and 20:36 runs also have rows in `sessions.csv` (copies of the logs in `tools/data/`).

| Run | Condition | Result |
|---|---|---|
| 20:22 (`musikey-20261218-202202`) | watch on the wrist, speaker at the side, more than 1 m away | F♯ minor, p 0.36, unsure (histogram 64% F♯, no music visible); cause not established |
| 20:21 and 20:33 (`…202129`, `…203318`) | silence or too quiet | no estimates at all (every frame under the loudness gate) |
| 20:36 (`musikey-20261218-203622`) | watch about 20 to 30 cm from the speaker | **G major, p 0.88, lead 0.83, 3/3 votes, confident**; right in 38 of 39 estimates |
| 20:44 to 20:45 (`…204444`, `…204516`, `…204539`) | same volume, watch on the wrist | `204444`: no estimates; the next two: G major (94% and 93% of the session) |

Reading: the watch microphone path works. For this quiet recording at this volume the working range is about 1 m. Beyond it either nothing passes the loudness
gate or the few frames that do may be dominated by one steady tone, which the model then reads as a key. A louder recording reaches farther.
Possible app change, not made: say "too quiet, move closer" instead of showing nothing or a confident-looking wrong key.

## T3b: Preflight checks of the unattended runner (2026-12-20 to 2026-12-23)

`python tools/watch_batch.py check` plays one clip and launches the app with `-autolisten`, then looks for a new log on the watch. The clip is always the same:
`fmak/audio/Electronic/042748.wav`, reference A minor; the clean-file analysis says D minor (p 0.46, a fifth neighbor of the reference). Playback at -18 LUFS (volume 82) from 2026-12-20 15:43 on.
The watch sat on a tripod on its charger about 50 cm from the point where the laptop's display and keyboard meet.

| When | Watch state | Result |
|---|---|---|
| 2026-12-20, about 15:35 | passcode on | the launch command failed: devicectl read `-autolisten` as its own `-t` option. Fixed by passing the argument after `--` |
| 2026-12-20, about 15:43 | passcode on, dark | launch took 5.8 s, **no log**; the watch showed the green charging clock, not the app |
| 2026-12-20, 15:46 | woken and unlocked by hand with the passcode, then idle | pass: 38 estimates, **D minor p 0.58** (log `20261220-154624`) |
| 2026-12-20, about 15:53 | passcode on, dark | launch took 5.4 s, **no log**; the passcode keypad appeared on the watch for a moment, then the screen went dark |
| 2026-12-21, 09:48 | **passcode off**, dark | pass: 39 estimates, **C major p 0.31**, unsure (log `20261221-094839`) |
| 2026-12-23, about 18:20 | passcode toggled off again since the last Mac connection | no check: the Mac could not connect to the watch (see below); fixed by unpairing and re-pairing |
| 2026-12-23, 18:25 | passcode off, dark | pass: 39 estimates, **C major p 0.44** (log `20261223-182559`) |

What this shows:

- **The app only listens when it reaches the foreground.** With a passcode on and the watch locked, the launch command starts the app in the background
  (the charging clock stays on screen), the listening session never starts and no log is written. With the passcode off, or the watch unlocked by hand, the app comes
  up on screen without anyone touching the watch and records. Both launches with a passcode on and a locked watch failed to record (2026-12-20 about 15:43 and about 15:53).
  Every launch with the passcode off or the watch unlocked by hand produced a log: the checks above and all 368 launches of T4.
- **The same clip answered differently each time.** Four runs of the same clip (including pilot clip 1 of T4 on 2026-12-21 at 09:52, which gave F major p 0.31) produced D minor (p 0.58), C major (0.31),
  F major (0.31) and C major (0.44). Against the reference A minor these are a fifth, a relative, an "other" and a relative. The watch is not a repeatable measurement of one clip at this level;
  the clean-file analysis gives D minor. Only one clip was repeated, so this says "can differ", not how often.
- **The Mac lost its connection to the watch twice, each time after the watch passcode was changed** (turned off on 2026-12-20; turned on for travel and off again on 2026-12-23). The passcode
  is not proven to be the cause. On 2026-12-20 the fix was pairing again with the iPhone's Bluetooth off; on 2026-12-23 unpairing in Device Hub was enough. The pairing procedure is in
  `docs/DESIGN.md`, "How the watch finally connected to Xcode", and in the notes file.

## Open questions

- How much of the T4 loss against the clean file comes from the microphone and room, how much from the level, and how much from the app starting about 2 s into the clip.
- Whether the watch needs the passcode off for the unattended runner only because of the launch path (a possible app-side fix: stay in the foreground on its own).
