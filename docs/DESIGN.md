# Design notes

## Goal
Identify the musical key of music playing through a speaker, using an Apple Watch SE 3 (GPS) with a paired
iPhone. An always-on Vultr instance may help.

## Options considered
| Option | Idea | Verdict |
|---|---|---|
| A. Watch only | Mic -> chroma -> key profiles, on the watch | Built first |
| B. Watch -> server | Upload ~15 s; Essentia/madmom return the key | Planned as a second opinion |
| C. Identify, then look up | ShazamKit name, then a key database | Weak: no stable key source, fails on live/remixed/transposed audio |
| D. A + B | Live estimate on the watch, optional refinement on the server | Target design |

## Constraints
- watchOS runs the app only while it is frontmost with the wrist raised, so capture is a short foreground
  session (20 s), not background listening.
- The GPS-only watch reaches the network through the paired iPhone or known Wi-Fi.
- Mic mode is `.measurement` (no automatic gain control or voice processing).

## Algorithm (watch)
1. Frames of 16384 samples (8192 below 32 kHz), Hann window, 50% overlap, real FFT.
2. Fold FFT bins between 100 Hz and 2 kHz onto 12 pitch classes (C = 0), octaves collapsed.
3. Each frame's chroma vector is normalized to sum 1 and added to a running 12-bin histogram.
   Frames below RMS 0.002 are skipped as silence.
4. Pearson correlation of the histogram with 24 rotated profiles (12 major, 12 minor), for each of three
   profile sets: Krumhansl-Kessler (listening experiments), Temperley (Kostka-Payne corpus) and
   Aarden-Essen (Essen folk songs). Rotating a profile by n semitones transposes it.
5. Consensus: the key with the highest mean correlation over the three sets. The result is "confident"
   only if at least 2 of 3 sets pick that key as their own winner and its mean r is at least 0.5;
   otherwise the UI shows the key with a "?" and "unsure".
6. The UI shows the consensus key, the runner-up, votes, r, and the lead over the runner-up.

Why a vote: on a Fauré recording (D♭ major) the Krumhansl profile alone answered A♭ major, the dominant,
because it weights the fifth heavily; the other two profile sets answered D♭ major with a clear lead.

`tools/check_key_pipeline.py` is a NumPy port of steps 1-4 used for validation.

## Key profile sources
Values in `KeyDetector.swift` and `tools/musikey_ref.py` were checked against music21's source
(`music21/analysis/discrete.py`, which cites the Humdrum `keycor` manual, https://extras.humdrum.org/man/keycor/).
- **Krumhansl-Kessler**: Krumhansl & Kessler (1982), "Tracing the dynamic changes in perceived tonal
  organization in a spatial representation of musical keys", Psychological Review 89(4); also Krumhansl (1990),
  *Cognitive Foundations of Musical Pitch* (Oxford). keycor: "strong tendency to identify the dominant key as the tonic".
- **Temperley / Kostka-Payne**: Temperley, "A Bayesian key-finding model" (MIREX 2005 abstract) and *Music and
  Probability* (MIT Press, 2007), Table 6.1. keycor: "strong tendency to identify the relative major as the tonic
  in minor keys". One library (partitura) prints 0.048 for the minor profile's second value where MuseScore and
  music21 print 0.084, which looks like a typo; we use 0.084.
- **Aarden-Essen**: Aarden (2003), *Dynamic melodic expectancy*, PhD thesis, Ohio State, from the Essen Folksong
  Collection. keycor: "weak tendency to identify the subdominant key as the tonic". music21 says the origin of the
  minor weights is unknown and recommends the set for major keys only.

Search keywords: "humdrum keycor Aarden-Essen weights", "music21 discrete.py AardenEssen TemperleyKostkaPayne",
"Temperley Bayesian key-finding model Kostka-Payne profiles", "Krumhansl Kessler 1982 tracing the dynamic changes".

## Evidence so far
`tools/data/sessions.csv` lists the songs tried, their reference keys and where each reference came from
(`user-stated` or `unverified-claim`). `python tools/evaluate_logs.py` re-scores the logged sessions.
Findings from the first three logs (references: Fauré D♭ major, Wayfaring Stranger A minor, Sixteen Tons B minor):
- Fauré: found by the vote, not by Krumhansl alone (which said A♭, the dominant).
- Wayfaring Stranger: the consensus was A minor in 36 of 39 estimates, but the final one is flagged unsure
  because Aarden-Essen voted D major (A natural minor and D Dorian share the same notes).
- Sixteen Tons: flagged unsure almost throughout (near-flat histogram: bass-heavy, percussive, possibly detuned);
  the reference B minor ranked #2. Krumhansl alone said B minor all along.
- When the app was confident it was right in 60 of 64 estimates.

## Live test recordings (speaker playback)

YouTube recordings used for the speaker-to-microphone tests (simulator and real watch). `tools/songs_batch.py` plays each from a fixed offset
(`&t=<seconds>s`); offsets used so far are 0, 30, 60, 90, 120 and 150 s. Reference keys come from Andreas, for the sheet-music ones from the licensed sheet
music of that performance. A reference is the piece's home key, so a 20 s window of a modulating piece can legitimately sit in another key.

| Piece | Reference key | URL |
|---|---|---|
| Fauré: Cantique de Jean Racine, Op. 11 | D♭ major (home key; windows at 60 s and 120 s sound minor, F minor likely right locally) | https://www.youtube.com/watch?v=g16zSj6Ynko |
| Wayfaring Stranger | A minor | https://www.youtube.com/watch?v=Ti-FtTz8t5U |
| Sixteen Tons (standard recording) | B minor | https://www.youtube.com/watch?v=BSvORvIjZiU |
| Sixteen Tons (first, Google-search video; earliest sessions only) | B minor | http://www.youtube.com/watch?v=RRh0QiXyZSk |
| Minuet in G major (real-watch runs, 2026-12-18) | G major | https://www.youtube.com/watch?v=icZob9-1MDw |

## Known weaknesses
- Relative major/minor (C vs Am) and dominant (C vs G) confusion; the UI shows the runner-up for this reason.
- Songs that modulate; detuned recordings (tuning offset is a fixed 0 cents for now).
- Bins below about 100 Hz are too coarse to separate semitones, so bass fundamentals are not used directly.

## Next
1. Grow the corpus in tools/data and use it to tune the confidence thresholds.
2. Tuning estimation (histogram of peak deviations from the nearest semitone).
3. Bass handling (longer FFT / lower band edge) and percussion suppression.
4. Sliding-window estimate with smoothing for modulations.
5. Real-watch test (the simulator listens through the Mac's mic and a distant speaker).
6. Server option: Essentia key extractor behind HTTPS with a token.

## Offline evaluation on GTZAN (2026-12-16)

Corpus: GTZAN (1000 clips, 30 s, 10 genres) under `test_music/gtzan`, labels from Lerch and VISAL merged in
`manifest.csv`. **Gold** tracks: both label sources agree (mode label usable), plus all of classical (VISAL only:
relative-major key family). Fixed split, `tools/data/gtzan_splits.csv` (60 % dev with 5 CV folds, 20 % val, 20 % test,
stratified by genre, seed 20261216). Validation/test use is logged in `tools/data/split_uses.log`. **The test split
has not been used yet**; it gets one final measurement (`--final-test`).

Tools: `eval_gtzan.py` (score the app's pipeline), `sweep_cv.py` (front-end sweep), `sweep_tuning_mode.py` (tuning,
mode bias, harmonic spill, confidence), `learn_profiles.py` (learned key model), `swift_eval/` + `compare_eval.py`
(the real Swift code vs the Python port: identical on all 1000 tracks), `gtzan_live.py` / `gtzan_batch.py`
(random speaker-to-microphone tests; the watch app accepts the launch argument `-autolisten`).

Results (MIREX = exact 1.0, fifth 0.5, relative 0.3, parallel 0.2):
- Baseline (100-2000 Hz, |X|, three-profile vote): dev 0.604, val 0.555.
- Front end |X|^1.5, 100-800 Hz: dev 0.653, val 0.686. Lowering the bass floor to 50-70 Hz, longer FFT, and magnitude
  compression (<1) did not help (compression hurt a lot).
- No gain: tuning estimation, subtracting harmonic spill (3rd/5th/7th partials), a minor-key bias (+0.01, not adopted).
- Learned key model (softmax regression, 24 weights + 2 biases, tonic-aligned): 5-fold CV on dev 0.702 (+0.048 over
  the vote, z 2.9); on val 0.762 vs 0.686 (+0.076, z 2.5). It replaces the vote as the decision; the symbolic
  profile sets remain as informational votes. Confidence = probability of the winning key >= 0.4 (dev CV: 59 % of tracks,
  73 % exact; below it 40 % exact).
- Speaker path (sparky's speaker, 23 tracks, before the new front end): live and offline results agreed on 14 of 23 tracks,
  with similar accuracy.
- Session log columns `r_best`, `r_second`, `r_third` now hold the learned model's probabilities (older logs: correlations).

### Held-out test and later experiments (2026-12-16)

- **Final test (143 mode-labeled tracks never used for training or choices):** learned model MIREX 0.715, exact 60.8 %;
  the old three-profile vote on the same front end 0.645, 52.4 % (difference +0.069, z 2.3). The shipped model was fit
  on dev+val (575 tracks); the test split was measured once (`tools/learn_profiles.py --train dev,val --eval-split test
  --final-test`, logged in `tools/data/split_uses.log`). Do not tune against it any more.
- **Genre-specific models (`tools/genre_oracle.py`, `tools/genre_predict.py`, dev only):** with the *true* genre, shared
  weights plus lightly shrunk per-genre offsets gain +0.045 MIREX (0.702 -> 0.747, z 3.1). With a genre guessed from
  45 cheap audio features (55 % accuracy; blues 22 %, hip-hop 24 %, rock 29 %) the gain vanishes (+0.007, z 0.7;
  hard assignment -0.011). Not pursued: it would need a much better genre classifier than the watch should carry.
- **Bass-band histogram as extra input (`tools/bass_experiment.py`, dev only):** four band/FFT variants, all within noise
  of the main-only model (best +0.012, z 1.1); parallel-key errors did not drop. Dropped.
- **Why two biases:** a softmax is unchanged by adding one constant to all 24 logits, so only the difference between
  the major and minor bias matters (a major/minor prior, fit to GTZAN's label mix, favoring minor by about 3.4x). Likewise
  the 12 weights per mode only matter up to an additive constant, because `12h - 1` sums to zero.
- **Your own songs at fixed start offsets (`tools/songs_batch.py`, speaker -> simulator microphone):**
  Wayfaring Stranger A minor at 60 s and 120 s; Sixteen Tons B minor at 60 s and 120 s (the old vote said unsure/F# major);
  Faure Cantique (D-flat major): 0 s and 30 s D-flat major (p 0.93, 0.92), 60 s and 120 s F minor, 90 s A-flat major
  (p 0.89), 150 s B-flat minor. The middle of the piece sits in neighboring keys (dominant, relative minors), so one
  20 s window answers "what key is this stretch in", not "what key is the piece in".
- **Usage rule:** choose the segment yourself, preferably the last ~20 s of a piece, which usually ends on the tonic
  (fade-outs and non-tonic endings are the exceptions). Temporal tracking (decayed histogram, HMM over per-window key
  probabilities) was considered and not built: it only matters if the app must find the home key without a human
  choosing the segment.
- **Open items:** test on a real Apple Watch SE 3 (Developer Mode, deployment target 26.6); the Vultr "second opinion"
  server; classical ground truth with mode labels (GTZAN classical has family labels only); the app's probabilities
  are calibrated on GTZAN, so expect the 0.4 confidence threshold to move on other music.

### Real-watch test (Apple Watch SE 3): pending (2026-12-17)

Status: not done. The simulator results (speaker -> Mac microphone -> watch simulator) and the held-out GTZAN test
stand; what the real watch would add is its own microphone path.

What was done: team ID 64KHSF28Y7 is set on all targets; iPhone 14 Pro (iOS 27.3) has Developer Mode on and shows as
`connected` in `xcrun devicectl list devices`; the iPhone was registered to the developer account on the first build.

What blocked it:
- The `musikey` target is a Watch-only container (`ITSWatchOnlyContainer`); running its scheme fails with
  "WatchOnlyAppContainerNotInstallable". The `musikey Watch App` scheme must be run, with the physical watch as destination.
- The physical watch never appears: not under Devices in Product > Destination, not in Device Hub, and not in
  `xcrun devicectl list devices` (only simulators and the iPhone). The watch's Settings > Privacy & Security shows no
  Developer Mode item, which only appears after Xcode has connected to the watch.
- The iPhone's Watch app keeps showing "Finish Setting Up Your Apple Watch"; tapping it opens a black screen that
  dismisses without error. The watch (watchOS 27.3) also asked to sign in to the Apple Account again.
- Tried without success: Developer Mode on the iPhone, restarting iPhone, watch and Xcode, removing sparky from the
  iPhone's Developer > Paired Computers and re-trusting, keeping the watch awake and near the iPhone, checking that
  the iPad shows as `available (paired)` (so sparky reaches devices over the network).
- Wi-Fi and Bluetooth on the Mac are reportedly needed for Xcode to detect a watch. Other Xcode 27 users report
  the same symptom (watch absent from devicectl, no Developer Mode item) on Apple's developer forums.

Next step if wanted: unpair and re-pair the watch (Watch app > All Watches > Unpair; restore from the backup that iOS
makes), then re-check `devicectl list devices`; the Developer Mode toggle should appear once a watch row shows up. Install via
the `musikey Watch App` scheme. Logs come back through Device Hub or Xcode > installed apps > Download Container
(the app writes `musikey-*.tsv` into its Documents folder); copy them to `tools/data/` and add rows to `sessions.csv`.

#### How the watch finally connected to Xcode (found 2026-12-18; made reliable 2026-12-21)

> **IMPORTANT: TURN OFF THE iPHONE'S BLUETOOTH BEFORE PAIRING THE WATCH WITH XCODE. WITHOUT THAT THE PAIRING FAILS.**
>
> **To pair the watch with Xcode:**
>
> 1. **Critical: turn off iPhone Bluetooth during the pairing.**
> 2. Start Xcode.
> 3. Open Device Hub: Product > Destination > Manage Devices.
> 4. Put Device Hub into pairing mode: in the left column, "+" to add a device > Pair nearby device.
> 5. On the watch: Settings > Privacy & Security > Developer Mode.
> 6. At the bottom, find the laptop as a device willing to pair ("Pair with <Mac>"). Tap it and confirm.
> 7. The laptop shows a pairing number and the watch shows a number pad. Enter the number.
>
> These variations were tested and do **not** matter: laptop Wi-Fi off, iPhone Wi-Fi on, watch passcode set or not set.
>
> **2026-12-28 exception:** pairing the watch again, after the iPhone target was added, failed with the iPhone's Bluetooth off
> (the watch showed a wait cursor and the Mac showed no number) until **sparky's Wi-Fi was turned off as well**. So if step 7 does not
> show a number, turn the Mac's Wi-Fi off too. Not tested: whether the Mac's Wi-Fi off alone is enough.
> Only the iPhone's Bluetooth matters. Under these conditions pairing is reliable and Device Hub shows a pairing number.
> If Developer Mode is not turned on yet on the watch, see "Turning on Developer mode in the watch" in `~/WORKSTAT/notes.txt`
> (Settings > Privacy & Security > Developer Mode > On, confirm the restart, confirm "turn on" again after the reboot).

What the failure looked like (2026-12-20, after the passcode had been switched off on the watch): `devicectl` reported
"The device rejected the Bluetooth connection attempt ... may have been unpaired from this Mac", while `devicectl list devices`
still said "available (paired)"; Device Hub showed the watch as "Currently Unavailable" with brief flickers of availability;
tapping "Pair with <Mac>" on the watch showed a wait cursor, no code appeared on the Mac, and the button came back. Stale
"Pair with <Mac>" buttons piled up on the watch. They survived quitting Xcode, restarting the watch and restarting the Mac.
Turning Developer Mode off and restarting the watch cleared them. Unpairing the watch (right-click it in Device Hub > Unpair)
removed it from `devicectl list devices`. None of that fixed the pairing by itself; turning off the iPhone's Bluetooth did.
Why the iPhone's Bluetooth interferes was not investigated.

Original 2026-12-18 account, kept for the record. Step 6 (Mac Wi-Fi on) turned out not to be needed:

Re-pairing the watch with the iPhone did not make the watch visible (the iPhone's "Finish Setting Up" banner stayed, its sheet
opened blank). What worked was pairing the watch with the Mac directly from Device Hub:

1. In Xcode: Product > Destination > Manage Devices... This opens the Device Hub.
2. Above the device list, to the right of the usual window controls, click the "+" sign.
3. Choose "Pair nearby device...". Device Hub opens a ready-to-pair window.
4. On the watch, Settings > Privacy & Security > Developer Mode now becomes available.
5. Turn Developer Mode on and let the watch reboot.
6. On the Mac that runs Xcode, turn Wi-Fi on.
7. After the reboot, on the watch go to Settings > Privacy & Security > Developer Mode again and scroll all the way down to
   "Pair with <name of the Mac running Xcode>". Tap it; the Mac shows a pairing security code to enter.

(Tried first without effect: unpairing and re-pairing the watch with the iPhone, removing the old watch, restarting all devices.
The iPhone's "Finish Setting Up" banner was not what blocked this; whether it still shows afterwards was not checked.)

Still to do after pairing: build and run the `musikey Watch App` scheme with the physical watch as destination, then copy the
session logs back (Device Hub or Xcode > installed apps > Download Container; the app writes `musikey-*.tsv` into Documents).

#### First runs on the real watch (2026-12-18)

The app installed on the Apple Watch SE 3 (after Clean Build Folder cleared a stale provisioning-profile error) and listens through the
watch's own microphone. Logs come back with
`xcrun devicectl device copy from --device <watch UDID> --domain-type appDataContainer --domain-identifier com.dresl.musikey.watchkitapp --source Documents --destination tools/data/watch_logs`
(the UDID does not change; every listening session is its own `musikey-*.tsv`). Copy the ones to score into `tools/data/` and add rows to `sessions.csv`.

Test piece: Minuet in G major, YouTube https://www.youtube.com/watch?v=icZob9-1MDw, played through sparky's speaker at macOS output volume 82,
YouTube Stats for nerds: Volume / Normalized 100% / 100%, content loudness -21.6 dB against a -14.0 dB target (a quiet recording that YouTube does not boost).

| Run | Condition | Result |
|---|---|---|
| 20:22 | watch on the wrist, speaker at the side, distance more than 1 m | F# minor p 0.36, unsure (histogram 64 % F#, no music visible) |
| 20:33 | silence, same room | no estimates at all (everything below the loudness gate) |
| 20:36 | watch about 20-30 cm from the speaker | **G major p 0.88, 3/3 votes, confident**, right in 38 of 39 estimates |
| later (log not pulled) | same volume, watch on the wrist, speaker to the right | no estimate until the watch was about 1 m or closer; then G major at once |

Reading: the watch microphone path works. At this volume and with this quiet recording the working range is about 1 m; farther away, either nothing
passes the loudness gate or the few frames that do may be dominated by one steady tone (the F# run; cause not established), which the model then reads as a key. A louder recording would
reach farther. Possible app change, not yet made: say "too quiet, move closer" instead of showing nothing or a confident-looking wrong key.

## FMAKv2 as out-of-domain test and extra training data (2026-12-17)

Data: FMAKv2 (Zenodo 12759100, CC BY 4.0): 5489 Free Music Archive songs with song-level key and mode from one annotator.
`tools/fmak_fetch.py` reads only those tracks out of `fma_large.zip` (range requests) into `test_music/fmak/` as 22.05 kHz mono
WAV (5485 fetched; 4 corrupt FMA mp3s skipped; audio is git-ignored, licences are per artist). Labels are balanced
(2810 major / 2679 minor) and genre metadata is mostly missing (3065 tracks have no `genre_top`).

1. **Out-of-domain test of the shipped (GTZAN-trained) model**, `tools/eval_fmak.py`, whole set, first 20 s of each clip:
   exact 49.5%, MIREX 0.609 on 5483 tracks (GTZAN held-out test: 60.8%, 0.715). Random guessing is 4.2% / 0.104; always
   answering C major is 10.0% / 0.190. Learned model beats the best single symbolic profile set (Temperley 0.593).
   Confident (p >= 0.4): 74.5% coverage, 56.1% exact; unsure: 30.3% exact. Major 53.1% exact, minor 45.8%.
2. **Splits**: `tools/fmak_splits.py`, 60/20/20 grouped by artist (1365 artists; train 3369, val 1206, test 910 tracks),
   seed 20261217, record in `tools/data/fmak_splits.csv`. Uses are logged in `tools/data/split_uses.log`.
3. **Training experiments** (`tools/train_fmak.py`; the softmax of the app, L2 swept): on FMAK validation, GTZAN-only 0.631,
   FMAK-train-only 0.651, GTZAN + FMAK train 0.651 (+0.020, z 2.6 against GTZAN-only). Config fixed in advance as GTZAN
   dev+val + FMAK train+val, lam 0.01. **Final FMAK test (909 tracks): shipped 0.606 -> new 0.612 MIREX (+0.006, z 0.7);
   exact 50.7% -> 51.0%. GTZAN test, second use: 0.715 -> 0.720 (z 0.3).** The validation gain did not survive the test.
4. **Cross-check**: a model trained on FMAK train only (never saw GTZAN) scores 0.716 on GTZAN dev+val (shipped 0.722, trained on
   it). The model transfers both ways: the limit is the representation (a 12-bin histogram and about 22 effective
   parameters), not the amount of data. More of the same data cannot help; only richer features or a richer model can.
5. **Confidence**: the new model is less confident (at p >= 0.4 only 36% coverage, 66% exact on FMAK test; at 0.3: 58%, 60%).
   Any retrained model needs its threshold re-chosen; the shipped model's 0.4 gives 74.5% coverage on FMAK.

Decision: keep the shipped model (no significant gain, so no change to the Swift constants and tests). FMAK is kept as a
second, larger evaluation set (histograms in `tools/data/fmak_hist.npz`). `tools/data/model_gtzan_fmak.npz` holds the
retrained weights in case they are wanted later.

## Front-end variants, segments and a hidden layer (2026-12-18)

All numbers: artist-grouped 5-fold CV on GTZAN gold dev+val (575) + FMAK train+val (4574); no test split touched.
Features cached once by `tools/extract_features.py` (first 20 s, four 5 s segments, four front ends; 28 s of compute);
comparison in `tools/feature_cv.py`; hidden layer as in `tools/nonlinear_cv.py`. Paired difference against the shipped
front end (v0, 20 s histogram, linear softmax; MIREX 0.633, exact 52.3%).

| Config | MIREX | exact | vs shipped (z) |
|---|---|---|---|
| shipped: v0, 20 s histogram, linear | 0.633 | 52.3% | |
| cqt (own constant-Q, 1 bin/semitone) | 0.577 | 46.8% | -0.056 (-12) |
| harm (sub-harmonic credit f/2, f/3) | 0.639 | 53.0% | +0.006 (2.2) |
| peak (local spectral maxima only) | 0.637 | 53.0% | +0.004 (1.7) |
| v0 + harm + peak concatenated, linear | 0.644 | 53.5% | +0.012 (5.5) |
| v0 + harm + peak, 16 hidden units | **0.655** | **54.7%** | **+0.022 (6.0)** |
| v0 + cqt + harm + peak, 16 hidden units | 0.649 | 54.2% | +0.016 (4.1) |
| v0, four 5 s segments, linear | 0.629 | 51.8% | -0.004 (-1.8) |
| v0, four segments, 16 hidden units | 0.604 | 48.6% | -0.029 (-6.6) |
| v0 + harm + peak, four segments, linear | 0.640 | 53.2% | +0.007 (3.2) |
| v0, 20 s, 16 hidden units | 0.642 | 53.3% | +0.009 (2.7) |

Findings: (1) temporal segments do not help: the segment models overfit or only match the 20 s histogram; (2) my constant-Q
chroma is much worse than the FFT-bin fold (a single bin per semitone centred on A = 440 is fragile to detuning; the FFT fold
sums every bin within a semitone), and it dilutes the other variants; (3) harmonic credit and peak picking each help a
little and add up, and the 16-unit hidden layer adds a bit more: +0.022 MIREX (+2.4 points exact) in total. About fifteen
configurations were compared here, so treat the best number as somewhat optimistic; the z-scores are not corrected for that.
Shipping it would mean three accumulators plus a 36-input hidden layer in Swift, a new confidence threshold and the full
Swift == Python check. Open: final test on the FMAK and GTZAN test splits (second and third use) only if we decide to ship.

### Candidate production model: held-out test (2026-12-18)

Model (`tools/final_mlp.py`): front ends v0 + harmonic credit + peak picking (3 x 12 = 36 inputs, 20 s histograms), tonic-tied,
linear term plus 16 tanh hidden units per mode (L2 0.01 on the linear weights, 0.001 on the hidden part), trained on GTZAN gold
dev+val + FMAK train+val (5149 tracks). Size and decay were fixed from the cross-validation sweep (8/16/32 units and three
decays all gave MIREX 0.648-0.655; 16 units, decay 0.001 was the best). Weights: `tools/data/model_mlp.npz`.

Out-of-fold on the training pool: MIREX 0.655, exact 54.7%. Confidence from the winning probability, out-of-fold:
p >= 0.4 gives 75.8% coverage with 62.0% exact (unsure: 31.6%); p >= 0.5 gives 58.3% coverage, 67.4% exact.

Test splits (each logged in `split_uses.log`; nothing was tuned on them):

| Split | Shipped model | New model | Paired difference |
|---|---|---|---|
| FMAK test (909 tracks, artist-disjoint) | MIREX 0.606, exact 50.7% | MIREX 0.645, exact 55.3% | +0.039 (z 3.8) |
| GTZAN test (143 tracks) | MIREX 0.715, exact 60.8% | MIREX 0.754, exact 66.4% | +0.039 (z 1.8) |

At the same threshold p >= 0.4 the new model is both more confident and more accurate when confident (FMAK test: 75.8%
coverage and 62.3% exact, against 69.3% and 57.3% for the shipped model), so the threshold stays 0.4. The gain on test is
larger than the cross-validation estimate (+0.022); the earlier linear retrain on FMAK had gained only +0.006 on the same FMAK
test split, so the improvement comes from the front ends plus the hidden layer, not from more data.

### Port of the hidden-layer model to the watch app (2026-12-19)

What changed in the app: `ChromaAnalyzer` now accumulates three histograms per frame (app, harmonic credit, peak picking;
`ChromaFeatures`); `KeyDetector.probabilities(features:)` evaluates the 16-unit hidden-layer model (weights in the generated
`LearnedModel.swift`, written by `tools/export_swift_model.py` from `tools/data/model_mlp.npz`); `minProbability` stays 0.4. The
symbolic profile sets still only vote. Session logs gain columns `hh_*` (harmonic) and `hp_*` (peak) after the `h_*` columns, so
logged sessions can be re-scored with the real model; old logs (app histogram only) are scored with that histogram standing in for
all three (`tools/evaluate_logs.py`, `KeyDetector.estimate(histogram:)`).

Python side: `tools/musikey_ref.py` has `histogram3` and `mlp_probabilities`; `eval_gtzan.py`, `eval_fmak.py`,
`check_key_pipeline.py`, `evaluate_logs.py` and `gtzan_live.py` use them. `histogram3` reproduces the cached features of
`tools/extract_features.py` to 2e-14 and `mlp_probabilities` reproduces the cross-validation code to 2e-16.
The old logged sessions score as before: Faure D-flat major (exact), Wayfaring Stranger A minor (exact), Sixteen Tons B minor
(exact, but unsure, p 0.16-0.20).

Parity check Swift == Python (needs a Mac): `swift run -c release --package-path tools/swift_eval gtzan-eval -- --out tools/data/gtzan_swift.csv`
then `tools/compare_eval.py tools/data/gtzan_eval.csv tools/data/gtzan_swift.csv`; for FMAK add `--root test_music/fmak --stride 10`
and compare with `tools/data/fmak_eval_mlp.csv`. The unit test `learnedModelMatchesPythonReference` pins the Swift hidden layer to
the Python probabilities on a fixed input.

Result (2026-12-18, run on the Mac): all 9 unit tests pass. Real Swift code against the Python reference: GTZAN 1000/1000 tracks
with the same key, votes and confidence flag (max probability difference 0.0000 at three decimals); FMAK (every tenth track, 548
compared, 1 skipped as too quiet) 548/548 identical. The hidden-layer model is in the watch app and verified; still to do:
the live speaker test with the new model, and the real-watch install.

First live run of the hidden-layer build (2026-12-18, simulator, speaker playback, fixed offsets 60 s and 120 s): Wayfaring Stranger (A minor) and
Sixteen Tons (B minor) correct in all four windows, with higher probabilities than the previous build (0.59-0.89 vs 0.48-0.71). Fauré at 60 s and 120 s
gives F minor (3/3 symbolic votes; unsure at 60 s, p 0.71 at 120 s). Andreas heard both windows as clearly minor, so F minor is probably the right local key
and the D♭ major reference is the piece's home key, not a per-window label. Fixed-window scores against a single global key undercount for modulating music.

## More test data, the unattended watch run, and the web page (2026-12-20)

**Further key-annotated datasets (candidates, none downloaded yet).** Checked on 2026-12-20:
- *Beatport EDM Key dataset* (GiantSteps-MTG, 1,486 two-minute excerpts, Zenodo 1101082, CC BY-SA 4.0) and *GiantSteps+* (600 excerpts, Zenodo
  1095691, revised labels with confidence levels, same license). Electronic dance music only; minor-heavy; use only single-key, high-confidence labels.
  Audio is Beatport preview snippets. The original labels came from user corrections, which is why the revised "+" version is preferred.
- *Schubert Winterreise Dataset* (Zenodo 3968388): expert global-key annotations per song, but only two of nine performances ship with audio (48 recordings),
  and many songs modulate. Useful as a small classical check, not as a benchmark.
- Not usable for from-file tests because the audio is not distributed: McGill Billboard, Isophonics Beatles/Queen.
- Already used: GTZAN-Key (Lerch + VISAL labels) and FMAKv2.

**Unattended speaker -> watch run:** `tools/watch_batch.py` (`check`, `plan`, `run`, `status`, `collect`; see its docstring). It plays held-out
clips (GTZAN test split with agreed labels, FMAK test split, capped per genre, interleaved across genres) at a fixed loudness through sparky's speaker,
launches the app on the real watch with `-autolisten` via `xcrun devicectl`, pulls the logs, pairs them with the clips by time and scores them against the
same clips analysed from the clean file. Output: `tools/data/watch_results.csv`. The loudness reference is -14 LUFS at volume 82; the quiet Minuet video was -21.6.

**Web page:** `python tools/build_web.py` writes `web/musikey/index.html` (static, inline CSS, no scripts) and `results.json`. The table uses exclusive outcome
columns plus three sums (same notes = exact+relative, same tonic = exact+parallel, fifth neighbor = exact+fifth), sure/right columns, and 95% intervals;
the watch rows read `watch_results.csv` and say "pending" until it exists.

**Watch test setup (photo `assets/test_setup_closeup.JPG`):** the watch sits on a tripod, on its charger, 50 cm from the point where the laptop's display and keyboard
meet, roughly where it was held for the earlier hand-held tests. Use `--where "watch on tripod, 50 cm from laptop speakers"`. Keep the laptop lid open.

## Test documentation

All test results, with conditions, numbers and how to reproduce them, are in `docs/test_results/` (start with its `README.md`).
