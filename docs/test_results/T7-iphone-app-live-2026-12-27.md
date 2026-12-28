# T7: The iPhone app, live, on the same clips

**Question.** Does the iPhone app, listening live, do as well as the iPhone recording of T6 scored offline? If yes, the watch's extra loss in T4 is not caused by the app, the operating system's audio session or live handling, and the iPhone version is worth shipping.

**Condition.** Phone app. sparky played the T4 clips (same plan, same order, same -18 LUFS and volume 82) while the Musikey iPhone app, started for each clip by the runner, listened for 20 s with the iPhone's own microphone, 50 cm from the laptop speakers, and wrote its session log. The logs were then paired with the clips and scored with the same code as T4.

## Setup and procedure

| Item | Value |
|---|---|
| Date | 2026-12-27, 20:55:20 to 2026-12-28 00:27:33 (about 3 h 32 min), the phone was left alone during the run |
| App | the iPhone and iPad target of commit 2ce66e3 (bundle `com.dresl.musikey`), same analysis code, model weights and 0.4 confidence threshold as the watch app (the files in `musikey/musikey Shared`) |
| Phone | iPhone 14 Pro, iOS 27.3, on a stand, prepared as described in the docstring of `tools/watch_batch.py` (cable to sparky, Auto-Lock never, Do Not Disturb on) |
| Distance, level | 50 cm from the point where the laptop's display and keyboard meet; every clip normalized to -18.0 LUFS, volume 82, as in T4 and T6 |
| Audio session | `AVAudioSession` category record, mode measurement (no automatic gain or voice processing); the same code as the watch app |
| Start of the window | the runner starts `afplay`, then launches the app 0.4 s later with `-autolisten`; the app's log starts 0.5 to 1.0 s after the clip begins (1 s resolution), so its 20 s window is roughly seconds 1 to 21 of the clip (the watch: about 2 to 22) |

Commands (run on sparky from the repository root, conda env active):

```
python tools/watch_batch.py --platform iphone check --lufs -18 --where "iPhone on stand, 50 cm from laptop speakers"   # one clip, whole chain
python tools/watch_batch.py --platform iphone run --lufs -18 --hours 5 --where "iPhone on stand, 50 cm from laptop speakers"
```

368 clips were played (369 in the plan; clip 245 is silent and was skipped, as in T4 and T6). Files: `tools/data/iphone_run.csv`, `iphone_run.log`, `iphone_logs/` (the 368 session logs), `iphone_results.csv`.

## Results (368 clips; a clip with no estimate counts as a miss; the app produced an estimate for every clip)

| Path | Exact | MIREX score | Sure | Exact when sure | No answer |
|---|---|---|---|---|---|
| Clean file, first 20 s (T4, "File") | 56.2% | 0.661 | 72% | 64% | 0 |
| iPhone recording of the speaker, scored offline (T6) | 49.2% | 0.603 | 65% | 61% | 0 |
| **iPhone app, live (this test)** | **48.1%** | **0.588** | **64%** | **59%** | **0** |
| Apple Watch app, live (T4) | 38.6% | 0.488 | 55% | 51% | 20 |

Outcomes of the iPhone app: exact 177, fifth 50, relative 34, parallel 20, other 87.

Paired differences in score (same clips; z from the paired differences, clustered by artist as described in the README):

| Comparison | Mean difference | z |
|---|---|---|
| iPhone app minus iPhone recording | -0.015 | -1.4 |
| iPhone app minus file | -0.074 | -3.7 |
| watch minus iPhone app | -0.099 | -4.5 |
| iPhone recording minus file (T6) | -0.058 | -3.0 |

Exact answers, clips exact in only one of two paths: iPhone app only 11, iPhone recording only 15 (McNemar chi-squared 0.6); iPhone app only 60, watch only 25 (14.4); iPhone app only 31, file only 61 (9.8).

Other observations:

- "Sure" answers: 236 of 368 (64%); exact for 140 of them (59%). The 132 unsure answers are exact for 37 (28%).
- By source (exact: app / recording / watch / file): GTZAN 53 / 58 / 51 / 65, FMAK 46 / 45 / 33 / 52.
- By genre (exact %: app / recording / watch / file): electronic 55 / 52 / 32 / 55, pop 50 / 52 / 38 / 50, rock 32 / 35 / 28 / 48, unknown genre 45 / 45 / 30 / 45, hip-hop 28 / 26 / 28 / 49, experimental 37 / 44 / 44 / 52, country 73 / 68 / 73 / 68, folk 73 / 68 / 27 / 59, jazz 33 / 44 / 50 / 61, reggae 61 / 61 / 22 / 72, disco 62 / 62 / 62 / 75, international 67 / 67 / 53 / 67, metal 47 / 60 / 53 / 73, blues 46 / 46 / 54 / 69, instrumental 33 / 33 / 0 / 33. Counts per genre are 13 to 40 (3 for instrumental); read single rows as hints.

## What this does and does not show

- The live app does as well as the offline analysis of a recording of the same playback (-0.015, within chance). So the iOS audio session in measurement mode, the buffering and the live handling add no measurable loss, and the drop from the file (-0.074) is the speaker, the room and the iPhone's microphone together.
- The watch loses a further 0.099 on the same clips with the same analysis code. That extra loss therefore comes from the watch's capture path: its microphone and its placement, anything watchOS does to the audio, or the charger and tripod. This run cannot separate those.
- It supports shipping an iPhone and iPad version. It does not promise 0.59 to every user: one phone, one speaker, one room, one level and one distance.

Caveats:

- The two nights (T4 and T7) and devices differ in placement by construction (device size and microphone positions).
- The clips are not independent (see the README, "Where the clips come from"). The genre rows have the same limitation as in T4.
- A single pass: no repeat of the iPhone path was made, so run-to-run variation is unknown.
- The app's window starts about a second into the clip, the watch's about two. T6 found no measurable effect from a 2 s shift on the recording (about 1 in 12 clips changes its answer, in both directions equally).

## Open questions

1. The watch next to the phone, both listening live at the same time, to remove the night-to-night differences.
2. Another speaker (external, flatter bass), to measure how much of the remaining 0.07 is the laptop speaker.
3. Other iPhones and an iPad, and the phone at other distances and in a pocket or on a table.
