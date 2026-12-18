# How musikey learns the key: a worked toy example

This note walks through the learned key model with a tiny example you can follow by hand: first the model the app
ships today (one histogram per 20 s clip), then the proposed variant that looks at several time segments.
All weights below are made up; they only show the mechanics. The real model has the same structure with 12 notes
instead of 4, and its weights come from training (see the last section).

## 1. The toy setup (Andreas's simplifications)

Instead of 12 semitones we have four pitch classes: C, C#, D, D#. The spectrum has 14 FFT bins, which comes out to two
bins per pitch class and octave. The power readings are integers, and the clip spans three time columns t1 to t3.
The seven note names are C4, C4#, D4, D4# in the lower octave and C5, C5#, D5 in the upper one (D5# does not occur).
The spectrogram looks like this:

```
D5    1   5   2
D5    1   5   2
C5#   2   1   5
C5#   2   1   5
C5    5   2   2
C5    5   2   2
D4#   3   1   2
D4#   2   2   2
D4    2   5   1
D4    1   5   1
C4#   1   1   5
C4#   1   1   5
C4    5   1   2
C4    5   1   2
     t1  t2  t3
```

The octave energies are the same at the maximum of each time column, so nothing favors an octave.

### What "fold" means

Summing the two bins inside each note gives one row per note (seven rows):

```
D5    2   10   4
C5#   4    2  10
C5   10    4   4
D4#   5    3   4
D4    3   10   2
C4#   2    2  10
C4   10    2   4
```

(Averaging these over time gives C4 5.3, C4# 4.7, D4 5.0, D4# 4.0, C5 6.0, C5# 5.3, D5 5.3. An earlier draft had 8.0
for D5; the correct value is (2 + 10 + 4) / 3 = 5.3.) But these seven numbers are still per octave, not a pitch-class
histogram. Two more things happen, in this order, and the app does both:

1. **Fold the octaves together, per time column.** C4 + C5 share one slot, C4# + C5# another, D4 + D5 another; D4# has no
   partner and stays alone.
2. **Normalize each time column to sum 1**, so a loud moment does not count more than a quiet one.

Octave-folded columns:

| | C | C# | D | D# |
|---|---|---|---|---|
| t1 | 20 | 6 | 5 | 5 |
| t2 | 6 | 4 | 20 | 3 |
| t3 | 8 | 20 | 6 | 4 |

Normalized (each row sums to 1):

| | C | C# | D | D# |
|---|---|---|---|---|
| t1 | .556 | .167 | .139 | .139 |
| t2 | .182 | .121 | .606 | .091 |
| t3 | .211 | .526 | .158 | .105 |

Finally **average over time** (across the columns, for each note):

**h = (C .316, C# .271, D .301, D# .112)**, which sums to 1. This single vector is the clip's pitch-class histogram,
and it is all the model sees. In the real app it has 12 entries, and each FFT bin between 100 and 800 Hz is assigned to
its nearest semitone before the fold.

## 2. Rotation: one set of weights for every tonic

The model centers h: x = 4h - 1 (with 12 notes: 12h - 1). Here

**x = (.264, .084, .204, -.552)**, which sums to zero.

Think of the model's weights as a **stamp**, one stamp for major and one for minor. Each stamp has one number per note
position, and it answers: "if this key's tonic is at position 0, how much does energy at position f (semitones above
the tonic) count as evidence for this key?" For example, a major stamp learns that the tonic and the fifth count for
the key and a half step above the tonic counts against it.

To score a candidate key we **rotate x so the candidate's tonic is at position 0**, then apply the stamp:

| Candidate tonic | Rotated x |
|---|---|
| C | (.264, .084, .204, -.552) |
| C# | (.084, .204, -.552, .264) |
| D | (.204, -.552, .264, .084) |
| D# | (-.552, .264, .084, .204) |

The rotations are the same four numbers cycled; nothing is recomputed from the audio. The same major stamp scores all
four major candidates and the same minor stamp scores all four minor ones. That is the sense in which one set of weights
serves all keys: the model learns what "a major key looks like relative to its tonic", never "C major looks like this
and G major looks like that". Without rotation each of the 24 real keys would need its own weights and would learn
from only 1/24 of the songs, and a song in C would teach nothing about a song in F#.

## 3. Scores and probabilities (made-up stamps)

Major stamp (+2, -1, +1, -2), minor stamp (+2, -2, 0, +1), biases ignored. A candidate's score is its stamp times its
rotated x (a dot product). For C major: .264·2 + .084·(-1) + .204·1 + (-.552)·(-2) = 1.75.

| Candidate | Score | Probability |
|---|---|---|
| **C major** | 1.75 | **.36** |
| C# major | -1.12 | .02 |
| D major | 1.06 | .18 |
| D# major | -1.69 | .01 |
| C minor | -0.19 | .05 |
| C# minor | 0.02 | .06 |
| D minor | 1.60 | .30 |
| D# minor | -1.43 | .01 |

The probabilities are the softmax of the eight scores (exponentiate each, divide by the sum). The model answers
C major, and the probability of the winner (.36) is its confidence. In the app, "unsure" means the winning probability
is below a threshold (0.4 today).

## 4. One training step

Assume this clip's true key is C major. The loss is the cross-entropy: minus the natural log of the probability given to
the true key, -ln(.36) = 1.03. The gradient for the major stamp is the sum over the four major candidates of
(probability - 1 if it is the true key, else 0) times that candidate's rotated x:

- C major: -.64 × (.264, .084, .204, -.552)
- C# major: +.02 × (.084, .204, -.552, .264)
- D major: +.18 × (.204, -.552, .264, .084)
- D# major: +.01 × (-.552, .264, .084, .204)

The sum is about (-.14, -.15, -.09, +.38). Training moves the stamp opposite to that: the first three numbers go up
and the last goes down, which raises C major's score and lowers the wrong rotations'. The minor stamp is also updated,
pushing the wrong minor candidates down.

Everything above is **one forward pass and one update**. The eight rotations are terms of a single sum, not eight
separate backprop cycles. In the real run the update sums over all training tracks at once (full-batch gradient descent,
2500 iterations), so each track contributes a small share and the final weights are the compromise that works best
across all of them. With about 24 effective weights the model cannot memorize individual clips.

## 5. Inference

Build the 20 s spectrogram, fold it into h, rotate it for each candidate, score the candidates with the two stamps,
softmax, take the highest. The app additionally computes three symbolic "votes" (Krumhansl-Kessler, Temperley,
Aarden-Essen profiles) but only for display.

## 6. The segmented variant (proposed, not built)

Instead of one histogram per clip, keep one histogram per time segment. In the toy, each time column is a segment (in
the real app: four 5 s segments of the 20 s window). Each segment is normalized and centered separately.
x = 4h - 1 per segment:

| | C | C# | D | D# |
|---|---|---|---|---|
| segment 1 (t1) | 1.222 | -.333 | -.444 | -.444 |
| segment 2 (t2) | -.273 | -.515 | 1.424 | -.636 |
| segment 3 (t3) | -.158 | 1.105 | -.368 | -.579 |

(The average of the three rows is the earlier x = (.264, .084, .204, -.552).)

**Rotation.** For each candidate, rotate all three segment vectors the same way, so every candidate gets a 3 x 4 table.
For D (tonic at position 2):

| | rotated x |
|---|---|
| segment 1 | (-.444, -.444, 1.222, -.333) |
| segment 2 | (1.424, -.636, -.273, -.515) |
| segment 3 | (-.368, -.579, -.158, 1.105) |

**The stamp becomes a grid**, one row per segment. A candidate's score is the sum over segments of (row times the
matching rotated segment). The same two grids (major, minor) score all four tonics.

Made-up grids: the first two segments use the major row (.5, -.3, .3, -.5) and the minor row (.5, -.5, 0, .25); the
last segment uses twice those rows (a toy "the ending counts double"). Scores:

| Candidate | Score | Probability |
|---|---|---|
| C major | 1.39 | .29 |
| C# major | -0.34 | .05 |
| D major | 0.22 | .09 |
| D# major | -1.27 | .02 |
| C minor | -0.92 | .03 |
| C# minor | 0.72 | .15 |
| **D minor** | 1.58 | **.35** |
| D# minor | -1.37 | .02 |

For C major, the three segments contribute +.80, +.76 and -.17: the first two segments fit, but the last one (which is
dominated by C#) disagrees, and with the doubled weight that hurts. For D minor the contributions are -.08, +.90 and
+.76. The winner changes from C major (.36 in section 3) to D minor (.35) because the model now sees the order and can
weight the ending differently. In a real model the grid values come from training, not from my choice.

**Properties worth knowing**

- **It contains the earlier model.** If every row of the grid is the old stamp divided by the number of segments, the
  score equals the old score exactly (the sum of rotated rows is the rotation of the average). So the segmented model can
  do at least as well as the shipped one on its training data; the question is whether it generalizes.
- **Parameter count.** Toy: 4 per mode before, 3 x 4 = 12 per mode now. Real: 12 per mode before, 4 x 12 = 48 per mode
  with four segments. More parameters can overfit, so it needs the same weight penalty and cross-validation as before;
  a constrained form (stamp times one weight per segment) would have only 12 + 4 numbers per mode.
- **Training is unchanged**: same softmax, same cross-entropy loss, one update per pass from a sum over candidates,
  now also over segments (each grid row gets the gradient from its own segment's rotated x).
- **What it could gain**: it can use the order and spread of the segments (stable key, strong arrival on the tonic at the
  end, a segment that disagrees because of a modulation). Averaging the segments back together gives nothing new.

## 7. How the toy maps to the real thing

| Toy | Real musikey |
|---|---|
| 4 pitch classes | 12 pitch classes, C = 0 |
| 14 FFT bins | 8192-sample frames at 22.05 kHz (4096 bins, ~2.7 Hz), band 100-800 Hz, magnitude^1.5, Hann window, 50% overlap |
| 3 time columns | ~100 frames per 20 s, quiet frames (RMS < 0.002) skipped |
| 8 candidate keys | 24 candidate keys (12 major + 12 minor) |
| made-up stamps | learned weights, 12 per mode plus a bias, trained on GTZAN (575 mode-labeled tracks), L2 strength 0.01, 2500 full-batch gradient steps |
| "unsure" threshold | winning probability < 0.4 |

Where to look: `tools/musikey_ref.py` (`histogram`, `learned_probabilities`, `estimate_app`), the Swift port in
`musikey/musikey Watch App/KeyDetector.swift` (`probabilities`) and `ChromaAnalyzer.swift` (the fold), training in
`tools/learn_profiles.py` (`softmax_fit`), the hidden-layer comparison in `tools/nonlinear_cv.py`, and results in
`docs/DESIGN.md`.
