# T4: Unattended run on the real watch (held-out test clips)

**Question.** What does a practitioner get when the music comes from a loudspeaker and the Apple Watch listens with its own microphone,
compared with analysing the same clips from clean files (T1)?

**Condition.** Watch, at 50 cm, one speaker, one room, one level (details below). The comparison rows are the same clips analysed as File.

## Setup

| Item | Value |
|---|---|
| Watch | Apple Watch SE 3 (watchOS 27.3), on a tripod, on its charger, screen up, passcode off, Developer Mode on; the app was started by the runner, nobody touched the watch |
| App | the hidden-layer build, confident at winning probability 0.4, 20 s listening window; no code change between the pilot and the main run (the app was reinstalled on 2026-12-21 at about 10:23 with a new icon only) |
| Speaker | the laptop's own speakers, macOS output volume 82 (unchanged by the runner and restored at the end) |
| Distance | 50 cm from the point where the laptop's display and keyboard meet to the watch |
| Level | every clip normalized to -18.0 LUFS integrated loudness with a peak limiter (`--lufs -18`); the measured result of the limiter step can be a dB or two off target for very quiet clips, and the level at the watch's microphone was not measured |
| Playback | `afplay` for 29 s from the start of the clip, the app launched 0.4 s later with `-autolisten`; the logs start 1 to 2 s after the launch command, so the app's 20 s window starts roughly 1.5 to 2.5 s into the clip, while the File analysis uses the first 20 s |
| Clips | held-out **test** clips only: the GTZAN test split (gold labels, 116 clips played) and the FMAK test split (labelled tracks, 252 played), capped at 40 per genre, 40 more of unknown genre; genres pooled by name (hiphop = hip-hop) and interleaved round-robin with seed 20261220, so a partial run stays balanced |
| iPhone | Bluetooth off (the state in which the Mac paired with the watch, see T3; whether it matters during a run was not tested) |

**Procedure** (from the repository root, conda env active):

```
python tools/watch_batch.py check --lufs -18 --where "watch on tripod, 50 cm from laptop speakers"     # one clip, whole chain
python tools/watch_batch.py run --lufs -18 --limit 5 --where "watch on tripod, 50 cm from laptop speakers"   # pilot, 2026-12-21 09:52
python tools/watch_batch.py run --lufs -18 --hours 5 --where "watch on tripod, 50 cm from laptop speakers"   # main run, 2026-12-23 18:27:54 to 22:01:34
```

The plan holds 369 clips (`tools/data/watch_plan.csv`). The pilot played clips 1 to 5, the main run played 6 to 369 and finished the plan in 3 h 34 min (about 35 s per clip). The runner
skipped one clip (#245, `fmak/audio/Hip-Hop/098567.wav`, silent or unreadable), so **368 clips were played**. Every launch produced a log; none failed. Each log is paired to its clip by time (the log is named after the moment the listen starts) and
scored with the same code as the app's logs.

**Data.** `tools/data/watch_results.csv` (one row per clip: reference, what the watch found, what the file analysis found), `watch_run.csv` and `watch_run.log` (the runner's own records), `watch_plan.csv`, and the raw logs in `tools/data/watch_logs/`
(named in the `log_file` column; the 368 sessions are the logs of 2026-12-21 09:52 to 09:55 and 2026-12-23 18:27 to 22:01). Summary: `docs/test_results/data/watch_overnight_by_genre.csv`.
Regenerate the numbers with `python tools/analyze_watch_run.py`.

## Results

### Overall

368 clips played, 348 produced an estimate, **20 produced none** (the app listened for 20 s and every frame stayed under its loudness gate). A clip with no estimate counts as a miss.

| | Watch | Same 368 clips, File |
|---|---|---|
| exact | **39%** (95% interval 34 to 44) | 56% |
| same notes (exact or relative) | 48% | |
| same tonic (exact or parallel) | 43% | |
| fifth neighbor (exact or fifth) | 51% | |
| no answer | 5% (20 clips) | 0% |
| MIREX score | **0.49** | **0.66** |

Counting only the 348 clips that produced an estimate, the watch has exact 41% and score 0.516 (the runner's own end-of-run summary prints these), against 57% and 0.664 for the same 348 clips as File.

The loss against the file is large and not noise (the clips are not fully independent: 252 FMAK clips come from 114 artists, one artist has 27 clips; clustering by artist leaves z at -7.7, see the README): paired score difference **-0.173** (z -7.5, 368 clips). Among the 348 clips with an estimate, 115 were exact on both paths, 27 only on the watch, 82 only from the file and 124 on neither
(McNemar chi-squared 26.8). The watch and the file found the **same key on 164 of the 348** clips.

### By genre

Layout as on the web page. "File exact" and "File score" are the same clips from the clean file. Rows with fewer than 20 clips are marked (few); read them as hints.

| Genre | Clips | Watch exact (95% interval) | Fifth | Relative | Parallel | Other | No answer | Watch score | File exact | File score |
|---|---|---|---|---|---|---|---|---|---|---|
| all genres | 368 | 39% (34 to 44) | 13% | 10% | 5% | 29% | 5% | 0.49 | 56% | 0.66 |
| electronic | 40 | 32% (20 to 48) | 15% | 5% | 0% | 30% | 18% | 0.41 | 55% | 0.68 |
| pop | 40 | 38% (24 to 53) | 12% | 15% | 2% | 22% | 10% | 0.49 | 50% | 0.64 |
| rock | 40 | 28% (16 to 43) | 20% | 10% | 15% | 28% | 0% | 0.43 | 48% | 0.58 |
| unknown genre | 40 | 30% (18 to 45) | 2% | 10% | 8% | 45% | 5% | 0.36 | 45% | 0.54 |
| hip-hop | 39 | 28% (17 to 44) | 23% | 3% | 5% | 38% | 3% | 0.42 | 49% | 0.58 |
| experimental | 27 | 44% (28 to 63) | 15% | 7% | 0% | 30% | 4% | 0.54 | 52% | 0.60 |
| country | 22 | 73% (52 to 87) | 0% | 18% | 0% | 9% | 0% | 0.78 | 68% | 0.77 |
| folk | 22 | 27% (13 to 48) | 9% | 27% | 5% | 27% | 5% | 0.41 | 59% | 0.72 |
| reggae (few) | 18 | 22% (9 to 45) | 11% | 11% | 0% | 44% | 11% | 0.31 | 72% | 0.81 |
| jazz (few) | 18 | 50% (29 to 71) | 17% | 6% | 6% | 22% | 0% | 0.61 | 61% | 0.68 |
| disco (few) | 16 | 62% (39 to 82) | 6% | 6% | 6% | 12% | 6% | 0.69 | 75% | 0.78 |
| international (few) | 15 | 53% (30 to 75) | 13% | 20% | 0% | 13% | 0% | 0.66 | 67% | 0.76 |
| metal (few) | 15 | 53% (30 to 75) | 13% | 0% | 7% | 27% | 0% | 0.61 | 73% | 0.85 |
| blues (few) | 13 | 54% (29 to 77) | 15% | 0% | 8% | 15% | 8% | 0.63 | 69% | 0.78 |
| instrumental (few) | 3 | 0% (0 to 56) | 0% | 0% | 0% | 100% | 0% | 0.00 | 33% | 0.33 |

Reading the table, with the intervals in mind:

- Exact accuracy drops in every genre but country (file 68%, watch 73%, 22 clips). Reggae (72% to 22%, 18 clips) and folk (59% to 27%) lose most; electronic, hip-hop, rock and metal lose 20 to 23 points; unknown genre, blues, international, pop, disco and jazz lose 11 to 15; experimental loses 8.
  Most single-genre differences are inside their intervals; pooled, the loss is clear.
- Genres do not rank the same as on files, but with 13 to 40 clips per genre the ranking is not reliable. The pooled figure is the result.
- The 20 no-answer clips are spread over genres (7 electronic, 4 pop, 2 each of reggae and unknown genre, 1 each of experimental, blues, disco, folk, hip-hop). For 14 of the 20 the file analysis is "sure", so they are not silent songs. The likely cause is a quiet
  passage at the microphone (an intro or a fade); this was not checked.

### GTZAN and FMAK clips

| Source | Clips | Watch exact | File exact |
|---|---|---|---|
| GTZAN test (gold) | 116 | 51% | 65% |
| FMAK test | 252 | 33% | 52% |

The watch loses about 14 points on GTZAN and about 20 on FMAK. GTZAN clips are 30 s excerpts, FMAK clips are conversions of mp3 files (T1); the difference between the two sources was not investigated.

### The "sure" flag

For the 348 clips with an estimate: the watch is sure for 59% (204 clips) and exact for 51% of those; unsure answers are exact 26% of the time. The file analysis of the same clips is sure for 72% (250) and exact 64% of those; unsure answers 37%.
The median winning probability is 0.44 on the watch and 0.52 from the file. The flag still separates better from worse answers on the watch, but it promises less than on files. The threshold 0.4 was fixed on files and was not retuned.

### Position in the run

| Clips | Watch exact | File exact |
|---|---|---|
| 1 to 122 | 45% | 64% |
| 123 to 244 | 35% | 57% |
| 245 to 368 | 35% | 48% |

The watch result falls with position, but so does the file result on the same clips, because the plan interleaves genres and runs out of the smaller ones, leaving rock, pop, hip-hop, electronic and unknown genre for the last third.
The ratio of watch to file stays near 0.6 to 0.7 throughout, so there is no sign of a drift with time (heat, battery, room) in this run.

### Exploratory: what the errors look like

Not planned in advance, offered as leads rather than findings.

- **A shift toward minor.** Of the 348 estimates, 66% are minor, against 55% minor references and 62% minor answers from the file. For major references the watch answers minor 53% of the time (file 37%); for minor references it answers minor 77% (file 84%).
- **The tonic is lost more than the mode.** The watch finds the right tonic for 159 of the 348 clips (46%), the file for 215 (62%). The 56-clip loss is spread over many intervals; the largest excesses over the file are nine semitones up (30 against 17 clips, which is a major reference read as its relative minor) and four semitones up (16 against 8).
  There is no single systematic offset (no constant sharp or flat shift).

## What these numbers do not show

- **Why** the watch path loses 17 points. Candidates: the laptop speaker's frequency response, the watch microphone, room reflections, the clip level at the microphone, the 2 s later start, ambient noise.
  This run varies none of them, so it cannot separate them.
- **Other placements, levels or speakers.** One speaker, one room, one level (-18 LUFS, volume 82), one distance (50 cm). In T3 a quiet recording at about 1 m gave no or wrong answers.
- **Repeatability.** Each clip was played once. T3 shows one clip answering differently across four runs.
- **Absolute accuracy on music in the wild.** The clips are 30 s excerpts or first-20-s clips from two public collections and the references are single-annotator labels.
- The clean-file results here are for the sampled test clips (56% exact), about the same as the pooled held-out test set (56.8%, T1) but from a different mix of genres.

## Open questions

1. Repeat 20 to 30 clips two or three times to measure run-to-run variation.
2. Repeat a subset at -14 LUFS and at -22 LUFS to see how level changes the loss.
3. Pass the clips through a recorded speaker-and-microphone response offline (without the watch) to see whether the loss is the acoustic path or the watch.
4. Start the app's window at the same point of the clip as the file analysis, or analyse the files from 2 s to 22 s, to remove the 2 s offset from the comparison.
5. Retune the "sure" threshold for the watch path if the app is to promise accuracy to users.
