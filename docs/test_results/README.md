# Test results

This folder documents every test of musikey: what was asked, how the test was set up, which data and commands
produced the numbers, what came out, and what the numbers do not show. `docs/DESIGN.md` holds the design story and the
modelling experiments; the tests are collected here so that, when the web page is finalised, the interesting results can be
pulled from one place.

## Index

| ID | Test | Dates | Clips / sessions | Headline | Document |
|---|---|---|---|---|---|
| T1 | Offline evaluation on clean files (GTZAN, FMAKv2), held-out test splits | 2026-12-16 to 12-19 | 143 + 909 test clips | FMAK test: exact 55.3%, score 0.645; GTZAN test: exact 66.4%, score 0.754 | [T1](T1-offline-file-evaluation.md) |
| T2 | Speaker to Mac microphone to **watch simulator** | 2026-12-16, 12-18 | 43 random GTZAN clips; 21 sessions of three songs at fixed offsets | Random GTZAN clips: exact 16 of 43; 21 three-song sessions: exact 15, fifth 1, relative 1, other 4 (the four are Fauré windows that sit in F minor) | [T2](T2-simulator-speaker-tests.md) |
| T3 | **Real watch**, by hand, plus the preflight checks of the unattended runner | 2026-12-18 to 12-23 | 2 Minuet sessions, 5 checks | Right at 20-30 cm, wrong or silent at more than 1 m; the same clip gave three different keys in four checks (D minor, C major, F major, C major) | [T3](T3-real-watch-hand-tests-and-checks.md) |
| T4 | **Real watch**, unattended run on held-out test clips | 2026-12-21 (5-clip pilot), 2026-12-23 (main run) | 368 clips, 15 genre groups | Watch: exact 39%, score 0.49. Same clips from the clean file: exact 56%, score 0.66 | [T4](T4-watch-unattended-run-2026-12-23.md) |
| T5 | Concert, choir and band, Christmas music, real watch | 2026-12-20 | 27 sessions, no reference keys | Not scored: no reference keys yet | [T5](T5-concert-2026-12-20.md) |
| T6 | **iPhone recording** of the T4 playback, scored offline with the app's model | 2026-12-25 | the same 368 clips | iPhone recording: exact 49%, score 0.60 (watch 0.49, clean file 0.66): about one third of the watch's loss is speaker and room, two thirds the watch itself | [T6](T6-phone-recording-2026-12-25.md) |
| T7 | **iPhone app, live**, on the T4 clips | 2026-12-27/28 | the same 368 clips | iPhone app: exact 48%, score 0.59 (iPhone recording 0.60, watch 0.49, clean file 0.66): the live app adds nothing measurable to the recording, so the watch's extra loss is in the watch's own capture path | [T7](T7-iphone-app-live-2026-12-27.md) |

## Conditions

Every result names the condition it was measured under. The same names are used on the web page.

- **File.** The first 20 s of a clean audio file go straight into the analysis code (Python reference or the Swift code). No
  loudspeaker, no microphone.
- **Simulator.** A speaker plays the music, the Mac's microphone picks it up, the Xcode watch simulator listens through it.
- **Watch.** A speaker plays the music and the microphone of the real Apple Watch SE 3 picks it up. Distances and levels are given per test.
- **Phone recording.** A speaker plays the music, an iPhone records it (Voice Memos, lossless), and the recording is analysed afterwards (T6).
- **Phone app.** A speaker plays the music and the Musikey iPhone app listens live with the iPhone's microphone (T7).

## Where the clips come from, and how independent they are

The held-out test clips (T1 offline, T4 on the watch) come from two public collections. Only test-split clips were used; the splits are fixed (see below).

| Source | Clips in T4 | Labels | Artists |
|---|---|---|---|
| GTZAN test split | 116 | gold key labels where annotators agreed (key families for some classical clips, see T1) | 70 artists. GTZAN itself has no artist field; names come from `tools/data/gtzan_artists.csv`, built on 2026-12-27 from B. L. Sturm's GTZAN index (107 of the 116 clips) and Shazam fingerprint matches (8 clips) as bundled in GTZAN-Bind; one country clip has no artist on record. Name spellings were only normalised (case, "The"), so a few artists may be counted twice. |
| FMAK test split (FMA tracks with key annotations) | 252 | single-annotator key labels | 114 artists. The split is **by artist**: an artist is entirely in train, validation or test, so no test artist was seen in training. (This does not hold for GTZAN, which was split by track.) |

Altogether the 368 clips come from **184 artists** (plus the one unmatched clip). 47 FMAK artists contribute more than one clip (185 clips between them); the largest artist alone contributes 27 clips (11% of all clips), 25 of them in hip-hop, where 33 FMAK clips come from only 5 artists. Artists tend to reuse keys, so
clips by one artist are not fully independent measurements. The T4 plan caps the clips per genre (40) but not per artist.

What this does to the numbers (computed 2026-12-27 for the paired watch-minus-file score difference of T4):
treating all 368 clips as independent gives z -7.5. Treating the clips of one artist as one cluster (185 clusters, the unmatched clip on its own)
gives the same mean difference (-0.173) and z -7.4, so the loss of the watch path against the file does not depend on this. The genre table of T4 and the 95% intervals do not account for clustering and are somewhat too narrow, most for genres dominated by a few artists (hip-hop, international).
Capping the plan per artist is a design change worth making for any new run.

## What an outcome means

Each answer is sorted into one group. For a song whose true key is G major:

| Outcome | Answer | Meaning |
|---|---|---|
| exact | G major | right tonic, right mode |
| fifth | D major or C major | same mode, a fifth up or down |
| relative | E minor | the relative key (same seven notes) |
| parallel | G minor | same tonic, wrong mode |
| other | any other key | |
| none | no answer | the app produced no estimate at all (watch tests only) |

The MIREX score weights the groups: exact 1, fifth 0.5, relative 0.3, parallel 0.2, other and none 0. It cannot be turned back
into per-group percentages, which is why every table here also gives the groups.

Summaries used in the tables:

- **same notes** = exact + relative (the same scale),
- **same tonic** = exact + parallel,
- **fifth neighbor** = exact + fifth,
- **sure** = share of clips for which the app showed a confident answer (probability of the winning key at least 0.4),
- **right when sure** = share of the sure answers that are exact.

Counting convention: unless a table says otherwise, **every clip that was played counts**, so a clip without an estimate is a
miss. Where a number is given only for the clips that did produce an estimate, it says so.

## Held-out discipline

Splits are fixed in `tools/data/gtzan_splits.csv` and `tools/data/fmak_splits.csv`; every use of a validation or test split is
logged in `tools/data/split_uses.log`. Test splits are for measuring, not for choosing. T4 plays clips from both test splits
through the watch; it measures the watch path and tunes nothing, and is logged as such.

## Where the data lives

- `tools/data/sessions.csv`: index of the hand-recorded sessions (T2, T3) with reference keys and their sources.
- `tools/data/watch_results.csv`, `watch_run.csv`, `watch_run.log`, `watch_plan.csv`: the unattended run (T4).
- `tools/data/watch_logs/musikey-*.tsv`: raw session logs pulled from the real watch (T3, T4, T5). Do not edit them.
- `tools/data/musikey-*.tsv`: raw session logs from the simulator and the first two real-watch runs.
- `tools/data/gtzan_live.csv`: the random GTZAN speaker tests (T2).
- `docs/test_results/data/`: summary tables written by the scripts below.

## Reproducing the summaries

From the repository root with the conda env active:

| Script | Produces |
|---|---|
| `python tools/analyze_watch_run.py` | the tables of T4 and `data/watch_overnight_by_genre.csv` |
| `python tools/list_log_estimates.py --from 20261220-190000 --to 20261220-235959 --csv docs/test_results/data/concert_2026-12-20_estimates.csv` | the table of T5 |
| `python tools/evaluate_logs.py` | the per-session scores of T2 and T3 |
| `python tools/build_web.py` | the web page tables (File rows from the held-out test CSVs, Watch rows from `watch_results.csv`) |

## Candidates for the web page

Things from here that read well for practitioners, to be chosen when the page is finalised:

1. The File table of T1 (held-out test clips, pooled by genre). Already on the page.
2. The Watch table of T4 (same layout). The data supports a plain message: through a speaker and the watch's microphone,
   expect about 40% exact and about half "same notes or fifth neighbor"; the clean-file figure is the ceiling.
3. The cost of the microphone path (T4): 17 points of score, on the same clips.
4. Distance and level matter (T3): one quiet recording was right at 20 to 30 cm and silent or wrong at about 1 m or more; T4 at 50 cm and -18 LUFS gave answers for 95% of clips.
5. The app's "sure" flag is less reliable on the watch (T4): right in 51% of sure answers against 64% from files.
6. Pieces that modulate (T2): a 20 s window reports the local key, not the home key.

## Adding a new test

Use the next free ID (T6, T7, ...) and a file name `T<N>-<short-description>.md`. Each document should have: the question; the
setup and conditions (device, distance, level, app build, who and what played); the procedure with the exact commands; where the data
is; the results with counts and intervals; what the numbers do not show; and open questions. Add one row to the index above.
Log any use of a validation or test split in `tools/data/split_uses.log`.
