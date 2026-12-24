# T2: Speaker to microphone to the watch simulator

**Question.** What does the loudspeaker-and-microphone path cost, and how does the app behave on real recordings of known pieces?
The Xcode watch simulator listens through the Mac's microphone, so these runs test the app code and a room, not the watch's own microphone (that is T3 and T4).

**Condition.** Simulator. Music from sparky's speaker (or a farther speaker for the first sessions), picked up by the Mac's microphone,
20 s listening window per session. Raw logs: `tools/data/musikey-*.tsv`; index: `tools/data/sessions.csv`.

## T2a: random GTZAN clips (2026-12-16, first model, before the hidden layer)

`tools/gtzan_live.py` drew genre-balanced random GTZAN clips without showing the answer, played each with `afplay`, and compared the simulator run
with the offline analysis of the same clean file. Results: `tools/data/gtzan_live.csv`, 43 clips (collected 14:20 to 22:06 that day). Seven clips carry only a key-family label (a major key or its relative minor)
and are scored "family hit" or "family miss" instead of by outcome group.

| Outcome | Simulator run | Same clips, clean file |
|---|---|---|
| exact | 16 | 14 |
| fifth | 5 | 6 |
| relative | 3 | 3 |
| parallel | 3 | 6 |
| other | 9 | 7 |
| classical family hit / miss | 3 / 4 | 4 / 3 |

The simulator run and the file analysis found the **same key on 29 of 43** clips; the simulator run was "sure" on 24. Accuracy through the speaker was
about the same as from the file on this small sample (first model, before the new front end), so the speaker-and-microphone path
cost little in this setting. The real watch (T4) is different: see there.

## T2b: three songs at fixed offsets

Pieces and URLs are in `docs/DESIGN.md`, section "Live test recordings". Each piece was started at a fixed offset (`tools/songs_batch.py`; offsets 0, 30, 60, 90, 120, 150 s) and the final estimate of the 20 s window scored against the
piece's **home key**. The logs below are re-scored by `python tools/evaluate_logs.py` with the **current** model; logs from before 2026-12-19 hold only the app histogram,
which then stands in for all three front ends, so those old rows are not exactly what the app showed at the time.

| Piece (home key) | Sessions | Exact | Other outcomes |
|---|---|---|---|
| Fauré, Cantique de Jean Racine (D♭ major) | 9 | 3 (the early session, 0 s, 30 s) | 90 s: A♭ major (fifth); 150 s: B♭ minor (relative); 60 s and 120 s: F minor, in all four runs (other) |
| Wayfaring Stranger (A minor) | 6 | 6 | |
| Sixteen Tons, standard recording (B minor) | 5 | 5 | |
| Sixteen Tons, first Google-search video (B minor) | 1 | 1 | |

Totals: 21 sessions, **15 exact, 1 fifth, 1 relative, 4 other**. All four "other" are Fauré windows at 60 s and 120 s, where the music is in F minor. Andreas hears
both windows as clearly minor, so F minor is probably the right key for that stretch and the D♭ major reference is the home key of the whole piece, not a per-window label.
A 20 s window answers "what key is this stretch in", not "what key is the piece in".

The 2026-12-18 sessions (hidden-layer build) repeat the 60 s and 120 s windows of 2026-12-16. Several Sixteen Tons answers are right but flagged unsure or carry few symbolic votes: the recording is bass-heavy and percussive with a near-flat histogram.

| Session log (`tools/data/`) | Piece and window | Final estimate | p | Votes | Outcome |
|---|---|---|---|---|---|
| musikey-20261216-103959 | Fauré, start, farther speaker | D♭ major | 0.57 | 2/3 | exact |
| musikey-20261216-195353 | Fauré @0 s | D♭ major | 0.78 | 3/3 | exact |
| musikey-20261216-195425 | Fauré @30 s | D♭ major | 0.64 | 2/3 | exact |
| musikey-20261216-194240 | Fauré @60 s | F minor | 0.61 | 3/3 | other |
| musikey-20261216-195458 | Fauré @90 s | A♭ major | 0.74 | 3/3 | fifth |
| musikey-20261216-194325 | Fauré @120 s | F minor | 0.69 | 3/3 | other |
| musikey-20261216-195530 | Fauré @150 s | B♭ minor | 0.87 | 2/3 | relative |
| musikey-20261218-164959 | Fauré @60 s, hidden-layer build | F minor | 0.38 (unsure) | 3/3 | other |
| musikey-20261218-165037 | Fauré @120 s, hidden-layer build | F minor | 0.71 | 3/3 | other |
| musikey-20261216-104102 | Wayfaring Stranger, start, farther speaker | A minor | 0.43 | 1/3 | exact |
| musikey-20261216-114407 | Wayfaring Stranger, rerun, farther speaker | A minor | 0.32 (unsure) | 0/3 | exact |
| musikey-20261216-194407 | Wayfaring Stranger @60 s | A minor | 0.69 | 2/3 | exact |
| musikey-20261216-194441 | Wayfaring Stranger @120 s | A minor | 0.65 | 2/3 | exact |
| musikey-20261218-165120 | Wayfaring Stranger @60 s, hidden-layer build | A minor | 0.59 | 2/3 | exact |
| musikey-20261218-165201 | Wayfaring Stranger @120 s, hidden-layer build | A minor | 0.70 | 2/3 | exact |
| musikey-20261216-104227 | Sixteen Tons (Google-search video), farther speaker | B minor | 0.20 (unsure) | 1/3 | exact |
| musikey-20261216-114141 | Sixteen Tons (standard), farther speaker | B minor | 0.16 (unsure) | 0/3 | exact |
| musikey-20261216-194515 | Sixteen Tons @60 s | B minor | 0.75 | 0/3 | exact |
| musikey-20261216-194551 | Sixteen Tons @120 s | B minor | 0.33 (unsure) | 1/3 | exact |
| musikey-20261218-165233 | Sixteen Tons @60 s, hidden-layer build | B minor | 0.89 | 1/3 | exact |
| musikey-20261218-165307 | Sixteen Tons @120 s, hidden-layer build | B minor | 0.62 | 1/3 | exact |

Probabilities and votes are as `python tools/evaluate_logs.py` prints them today (re-scored with the current model).

## Sessions without a log

Five early successes were noted before logging existed (listed in `sessions.csv` with no log file) and cannot be re-scored: Fauré (iPad playback), Mozart Requiem and Lacrimosa (D minor), Angeline the Baker and
Whiskey Before Breakfast (D major). 

## What these numbers do not show

- Three songs are an existence proof, not a measurement. The home-key references are the piece's key; window answers can legitimately differ (Fauré).
- The first-model results in T2a say nothing about the current model's speaker path; the hidden-layer build was checked on six windows only.
- The simulator listens through the Mac's microphone, whose response is not the watch's.
