# T6: The same clips, recorded by an iPhone and scored offline

**Question.** How much of the watch's loss in T4 comes from the loudspeaker and the room, and how much from the watch itself?

**Condition.** Phone recording. sparky played the T4 clips (same plan, same order, same -18 LUFS and volume 82) while an iPhone 14 Pro recorded the room in Voice Memos
(lossless, 48 kHz mono) at the position where the watch sat in T4, 50 cm from the laptop speakers. The recording was then analysed **offline** with the app's own front ends and model. The iPhone app was not built; this is
the phone's microphone and the room, measured with the watch's algorithm.

## Setup and procedure

- 2026-12-25, 18:21:58 to 21:52:51 (playback), two nights after the T4 run. Watch not involved. iPhone Bluetooth off, Do Not Disturb on, phone on its charger.
- `python tools/play_for_recording.py --lufs -18 --hours 5` played 368 clips (clip 245 skipped as silent, as in T4). Start times: `tools/data/phone_recording/play_log.csv`.
- The recording `tools/data/phone_recording/overnight.m4a` (818 MB, 5 h 5 min; **not in git**, see `.gitignore`) was cut into clips by `python tools/analyze_phone_recording.py align`.
  Alignment: the energy envelope of each played clip was matched against the recording. The two clocks relate by a straight line (recording time = 1.000022 x sparky time + 7.25 s); the 265 clips that matched well lie on it with a residual sd of 0.03 s (max 0.12 s). The 100 clips whose match was weak (quiet or flat clips) are placed on that line instead. Per-clip data: `alignment.csv`.
- `python tools/analyze_phone_recording.py score` analyses seconds 0 to 20 of every aligned clip (and, as a check, seconds 2 to 22) with `musikey_ref.histogram3` + `estimate_app` at 48 kHz, and writes `phone_results.csv`. The references and the watch and file results are those of T4.

## Results (368 clips, a clip with no estimate counts as a miss; the phone recording gave an estimate for every clip)

| Path | Exact | MIREX score | No answer |
|---|---|---|---|
| Clean file, first 20 s (T4, "File") | 56.2% | 0.661 | 0 |
| **iPhone recording of the speaker, offline** (0 to 20 s) | **49.2%** | **0.603** | 0 |
| Same, 2 to 22 s | 48.1% | 0.600 | 0 |
| Apple Watch, live in the app (T4) | 38.6% | 0.488 | 20 |

Paired differences in score (same clips; z from the paired differences, clustered by artist as described in the README):

| Comparison | Mean difference | z |
|---|---|---|
| iPhone recording minus file | -0.058 | -3.0 |
| watch minus iPhone recording | -0.115 | -4.9 |
| watch minus file (T4) | -0.173 | -7.4 |

So of the 0.17 the watch path loses against the clean file, about one third is already lost between the speaker and a good microphone (speaker, room, level) and about two thirds are lost between that microphone and the watch.
Exact answers: 63 clips are exact on the phone recording and not on the watch, 24 the other way round (McNemar chi-squared 16.6); against the file, 28 clips are exact only on the phone recording and 54 only from the file (chi-squared 7.6).

Other observations:

- The 2 s later start of the app's window (T4) is **not** a cause: scoring the recording from 2 to 22 s gives the same result as 0 to 20 s (0.600 against 0.603).
- "Sure" answers: 240 of 368 on the phone recording (65%), exact for 146 of them (61%); the 128 unsure answers are exact for 35 (27%). For comparison the file analysis is sure 72%, exact 64% when sure; the watch is sure 55% of all clips (59% of those with an estimate), exact 51% when sure.
- By source: GTZAN 58% exact on the phone recording (watch 51%, file 65%), FMAK 45% (watch 33%, file 52%).
- By genre (exact: phone / watch / file): folk 68 / 27 / 59, reggae 61 / 22 / 72, electronic 52 / 32 / 55, pop 52 / 37 / 50, unknown genre 45 / 30 / 45; the phone recording does not help in hip-hop (25 / 28 / 48) or rock (35 / 27 / 47), where speaker and room cost as much as the watch. Counts per genre are 13 to 40 (3 for instrumental); read these as hints.

## What this does and does not show

- It says that the watch's own path loses clearly more than the speaker and room do, **given this speaker, this room, this level and this recording device**. It supports building an iPhone app: a phone microphone placed where the watch sat recovers about two thirds of the watch's loss, on these clips.
- It does not say the iPhone app would reach 0.60. The recording was analysed offline from a lossless file at 48 kHz with no iOS audio session in between; a live app can change gain, sample rate, voice processing and buffering. The watch's gap may come from the microphone itself, from its audio path in watchOS, from the app's live handling, or from the charger puck and tripod; this run cannot separate those.
- The two runs were on different nights (2026-12-23 and 2026-12-25) with the same plan and settings. Placement of the phone against the watch was not identical by construction (different device size and microphone positions).
- The clips are not independent (see the README, "Where the clips come from"); the genre rows have the same limitation as in T4.
- The recording is a single pass. No repeat of the phone path was made, so run-to-run variation is unknown (T3 suggests it can be large for individual clips).

## Open questions

1. A live iPhone app on the same plan, to measure what the iOS audio session adds or removes (the original plan). Done: see [T7](T7-iphone-app-live-2026-12-27.md); the live app matches the recording.
2. A recording with the watch placed next to the phone (watch app live, phone recording) at the same time, to remove the night-to-night differences.
3. Another speaker (external, flatter bass) and the same phone recording, to measure how much of the remaining 0.06 is the laptop speaker.
