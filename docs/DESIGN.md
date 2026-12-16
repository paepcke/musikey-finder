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
4. Pearson correlation of the histogram with 24 rotated Krumhansl-Kessler profiles (12 major, 12 minor).
   Rotating a profile by n semitones transposes it, so the winner gives tonic and mode.
5. The UI shows the best key, the runner-up, r, and the lead over the runner-up.

`tools/check_key_pipeline.py` is a NumPy port of steps 1-4 used for validation.

## Known weaknesses
- Relative major/minor (C vs Am) and dominant (C vs G) confusion; the UI shows the runner-up for this reason.
- Songs that modulate; detuned recordings (tuning offset is a fixed 0 cents for now).
- Bins below about 100 Hz are too coarse to separate semitones, so bass fundamentals are not used directly.

## Next
1. Tuning estimation (histogram of peak deviations from the nearest semitone).
2. Sliding-window estimate with smoothing for modulations.
3. Server option: Essentia key extractor behind HTTPS with a token.
