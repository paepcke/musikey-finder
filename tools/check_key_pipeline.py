"""Reference implementation of the musikey chroma + key-matching pipeline.

A line-for-line NumPy port of ChromaAnalyzer.swift and KeyDetector.swift. Use it to
sanity-check the algorithm (and to experiment with parameters) without Xcode.

Run from the repository root, with the conda env active:

    python tools/check_key_pipeline.py

Exit status is 0 if every synthetic test case is detected correctly, else 1.
"""
import sys

import numpy as np

SR = 44_100.0
FRAME = 16_384                      # ChromaAnalyzer: 2^14 samples when sampleRate >= 32 kHz
MIN_HZ, MAX_HZ, MIN_RMS = 100.0, 2000.0, 0.002

# Krumhansl & Kessler (1982) probe-tone profiles, indexed from the tonic (KeyDetector.swift).
KK_MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KK_MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
MAJOR_NAMES = ["C", "D♭", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"]
MINOR_NAMES = ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "G♯", "A", "B♭", "B"]


def midi_to_hz(midi):
    return 440.0 * 2.0 ** ((midi - 69) / 12)


def synthesize(progression, seconds_per_chord=3.0, transpose=0):
    """Chords as lists of MIDI notes; each note gets two overtones (1, 1/2, 1/4 amplitude)."""
    blocks = []
    t = np.arange(int(seconds_per_chord * SR)) / SR
    for chord in progression:
        s = np.zeros_like(t)
        for midi in chord:
            f0 = midi_to_hz(midi + transpose)
            for harmonic, amp in ((1, 1.0), (2, 0.5), (3, 0.25)):
                s += amp * np.sin(2 * np.pi * f0 * harmonic * t)
        blocks.append(s / (len(chord) * 2))
    return np.concatenate(blocks).astype(np.float32)


def histogram(x, tuning_cents=0.0):
    """Sum of per-frame, sum-to-1 chroma vectors (ChromaAnalyzer.process)."""
    hop = FRAME // 2
    window = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(FRAME) / FRAME)
    k = np.arange(1, FRAME // 2)
    freq = k * SR / FRAME
    in_band = (freq >= MIN_HZ) & (freq <= MAX_HZ)
    midi = 69 + 12 * np.log2(freq[in_band] / 440) - tuning_cents / 100
    pitch_class = np.mod(np.rint(midi).astype(int), 12)     # C = 0
    bins = k[in_band]

    hist, frames = np.zeros(12), 0
    for start in range(0, len(x) - FRAME + 1, hop):
        frame = x[start:start + FRAME]
        if np.sqrt(np.mean(frame ** 2)) < MIN_RMS:
            continue
        mag = np.abs(np.fft.rfft(frame * window))
        chroma = np.bincount(pitch_class, weights=mag[bins], minlength=12)
        if chroma.sum() <= 0:
            continue
        hist += chroma / chroma.sum()
        frames += 1
    return hist, frames


def rank_keys(hist):
    """All 24 keys, best first, as (correlation, tonic, mode, name)."""
    out = []
    for mode, profile, names in (("major", KK_MAJOR, MAJOR_NAMES), ("minor", KK_MINOR, MINOR_NAMES)):
        for tonic in range(12):
            rotated = [profile[(p - tonic) % 12] for p in range(12)]   # transposition = rotation
            out.append((np.corrcoef(hist, rotated)[0, 1], tonic, mode, f"{names[tonic]} {mode}"))
    return sorted(out, reverse=True)


C_MAJOR = [[48, 60, 64, 67], [53, 65, 69, 72], [55, 67, 71, 74], [48, 60, 64, 67]]   # C F G C
A_MINOR = [[45, 57, 60, 64], [50, 62, 65, 69], [52, 64, 68, 71], [45, 57, 60, 64]]   # Am Dm E Am

CASES = [  # (label, progression, transpose, expected tonic, expected mode)
    ("C major", C_MAJOR, 0, 0, "major"),
    ("C major +3 (E♭ major)", C_MAJOR, 3, 3, "major"),
    ("A minor", A_MINOR, 0, 9, "minor"),
    ("A minor +2 (B minor)", A_MINOR, 2, 11, "minor"),
]


def main():
    failures = 0
    for label, prog, transpose, tonic, mode in CASES:
        hist, frames = histogram(synthesize(prog, transpose=transpose))
        ranked = rank_keys(hist)
        best, runner = ranked[0], ranked[1]
        ok = (best[1], best[2]) == (tonic, mode)
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {label:24s} frames={frames}  "
              f"best={best[3]} r={best[0]:.3f}  next={runner[3]} r={runner[0]:.3f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
