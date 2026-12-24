# T1: Offline evaluation on clean files

**Question.** How well does the analysis find the key when it is handed clean audio, before any loudspeaker or microphone is involved?
This is the ceiling for everything measured later (T2 to T4).

**Condition.** File: the first 20 s of each clip, analysed by the Python reference (`tools/musikey_ref.py`). The Swift code in the watch
app gives the same answers (parity check below).

## Data

| Collection | What | Reference keys | Used for |
|---|---|---|---|
| GTZAN | 1000 clips of 30 s, 10 genres | Lerch and VISAL labels merged; **gold** = both agree, plus all of classical (VISAL only, relative-major key family) | training, validation, test |
| FMAKv2 | 5489 Free Music Archive songs (5485 fetched, 4 corrupt mp3s skipped), mostly without genre metadata | one annotator, song level, key and mode | out-of-domain test, then training and test |

Splits (fixed, in `tools/data/`; every use is logged in `split_uses.log`):
GTZAN 60/20/20 stratified by genre, seed 20261216 (`gtzan_splits.csv`); FMAK 60/20/20 grouped by artist, 1365 artists, seed 20261217
(`fmak_splits.csv`; train 3369, val 1206, test 910 tracks, 909 of them scored).

## Results on the held-out test splits

Score = MIREX score (exact 1, fifth 0.5, relative 0.3, parallel 0.2). Model in the app: tonic-tied softmax over 24 keys with a 16-unit tanh
hidden layer on three front ends (app, harmonic credit, peak picking); confident when the winning probability is at least 0.4.

| Split | Earlier model (linear, one front end) | Model in the app (hidden layer) | Paired difference |
|---|---|---|---|
| FMAK test, 909 tracks | score 0.606, exact 50.7% | score 0.645, exact 55.3% | +0.039 (z 3.8) |
| GTZAN test, 143 tracks | score 0.715, exact 60.8% | score 0.754, exact 66.4% | +0.039 (z 1.8) |

On FMAK test the app model is "sure" for 75.8% of the clips and exact for 62.3% of those (earlier model: 69.3% and 57.3%).

**Pooled test set used on the web page** (GTZAN gold test 143 + FMAK test 909 = 1052 clips; `web/musikey/results.json`): exact 56.8%, same notes 65.7%,
score 0.660, sure for 75% with 64% of those exact. By genre the pooled numbers range from 33% exact (instrumental, 3 clips) to 75% (disco,
16 clips); genres with fewer than 20 clips are flagged on the page. The full per-genre table is on the page and in `results.json`.

## How the model got here (validation and cross-validation, not test)

Details and the tables are in `docs/DESIGN.md`; the main steps:

| Step | Result |
|---|---|
| three-profile vote on a 100 to 2000 Hz front end | GTZAN dev 0.604, val 0.555 |
| front end |X|^1.5 on 100 to 800 Hz | dev 0.653, val 0.686 |
| learned softmax (tonic-tied, 26 parameters) | dev 5-fold CV 0.702; val 0.762 against 0.686 for the vote |
| shipped (GTZAN-trained) model on all of FMAK, out of domain | exact 49.5%, score 0.609 |
| retrain with FMAK added (linear) | FMAK val +0.020, but on FMAK test only +0.006 (z 0.7): not shipped |
| three front ends plus 16 hidden units, 5-fold CV on GTZAN gold dev+val and FMAK train+val | score 0.655, exact 54.7% (shipped linear model 0.633, 52.3%) |

No gain from: tuning estimation, harmonic-spill subtraction, a minor bias, genre-specific models (the genre guess is too poor), bass-band
inputs, temporal segments, a constant-Q chroma (worse).

## Parity of the watch code

Swift code against the Python reference: GTZAN 1000 of 1000 tracks with the same key, votes and confidence flag; FMAK (every tenth
track, 548 compared) 548 of 548. All 9 unit tests pass.

## How often the test splits were used

`tools/data/split_uses.log`: GTZAN test three times (final test of the learned model, the FMAK retrain check, the hidden-layer model),
FMAK test twice (the FMAK retrain check, the hidden-layer model). T4 plays clips of both test splits through the watch; it measures the watch path only and
changes nothing.

## What these numbers do not show

- Reference keys are one person's judgment per collection; the ceiling for any key finder on these labels is below 100%.
- The probabilities are calibrated on GTZAN and FMAK; on other music the 0.4 threshold may move.
- 20 s of a piece that modulates answers "what key is this stretch in"; the references are home keys (see T2).
- GTZAN clips are 30 s excerpts, FMAK clips are 22.05 kHz mono conversions from mp3.

## Files

`tools/eval_gtzan.py`, `tools/eval_fmak.py`, `tools/final_mlp.py`, `tools/feature_cv.py`, `tools/nonlinear_cv.py`; results in `tools/data/gtzan_eval.csv`,
`fmak_eval_mlp.csv`; model `tools/data/model_mlp.npz`; Swift parity in `tools/swift_eval/`.
