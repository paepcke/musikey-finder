"""Reference implementation of musikey's key detection (NumPy port of the Swift code).

Shared by check_key_pipeline.py and evaluate_logs.py. Keep in sync with
KeyDetector.swift and ChromaAnalyzer.swift.
"""
import numpy as np

SR = 44_100.0
FRAME = 16_384                      # ChromaAnalyzer: 2^14 samples when sampleRate >= 32 kHz
MIN_HZ, MAX_HZ, MIN_RMS = 100.0, 800.0, 0.002
EXPONENT = 1.5               # each bin contributes |X|**EXPONENT (GTZAN sweep: 1.5 beat 1.0)

# Key profiles, indexed from the tonic. Each set is (major, minor).
# Values checked against music21's analysis/discrete.py (which cites the Humdrum `keycor` manual,
# https://extras.humdrum.org/man/keycor/), and the Krumhansl and Kostka-Payne sets against other sources too.
# Documented biases (keycor): Krumhansl-Kessler tends to pick the dominant as tonic; Aarden-Essen the
# subdominant; Temperley/Kostka-Payne the relative major for minor keys. Note: music21 says the origin of the
# Aarden-Essen MINOR weights is unknown and recommends them for major keys only.
PROFILES = {
    # Krumhansl & Kessler (1982) probe-tone ratings.
    "krumhansl": ([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
                  [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]),
    # Temperley's Bayesian key-finding profiles, from the Kostka-Payne corpus (Temperley 2007, Music and Probability, Table 6.1).
    "temperley": ([0.748, 0.060, 0.488, 0.082, 0.670, 0.460, 0.096, 0.715, 0.104, 0.366, 0.057, 0.400],
                  [0.712, 0.084, 0.474, 0.618, 0.049, 0.460, 0.105, 0.747, 0.404, 0.067, 0.133, 0.330]),
    # Aarden-Essen, derived from the Essen folk-song collection (Aarden 2003).
    "aarden": ([17.7661, 0.145624, 14.9265, 0.160186, 19.8049, 11.3587, 0.291248, 22.062, 0.145624, 8.15494, 0.232998, 4.95122],
               [18.2648, 0.737619, 14.0499, 16.8599, 0.702494, 14.4362, 0.702494, 18.6161, 4.56621, 1.93186, 7.37619, 1.75623]),
}
MAJOR_NAMES = ["C", "D♭", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"]
MINOR_NAMES = ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "G♯", "A", "B♭", "B"]

MIN_AGREEMENT = 2        # at least this many profile sets must pick the consensus key ...
MIN_MEAN_R = 0.5         # ... and the consensus key's mean correlation must reach this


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
        mag = np.abs(np.fft.rfft(frame * window)) ** EXPONENT
        chroma = np.bincount(pitch_class, weights=mag[bins], minlength=12)
        if chroma.sum() <= 0:
            continue
        hist += chroma / chroma.sum()
        frames += 1
    return hist, frames


HARMONIC_MAX_HZ = 2400.0
HARMONIC_WEIGHTS = (1.0, 0.5, 1.0 / 3.0)       # energy at f also votes for the pitch class of f/2 and f/3


def histogram3(x, tuning_cents=0.0):
    """The three front ends of the production model, accumulated like ChromaAnalyzer.process:
    (app, harmonic, peak) sums of per-frame sum-to-1 chroma vectors, and the frame count.

      app       FFT bins 100-800 Hz, |X|^1.5, nearest semitone (the histogram() front end)
      harmonic  bins up to 2400 Hz; a bin at f credits the pitch class of f/k (k = 1, 2, 3) with weight 1, .5, 1/3,
                where f/k must lie in 100-800 Hz
      peak      the app front end restricted to local spectral maxima
    """
    hop = FRAME // 2
    window = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(FRAME) / FRAME)
    k = np.arange(1, FRAME // 2)
    freq = k * SR / FRAME

    def pcs(f):
        return np.mod(np.rint(69 + 12 * np.log2(f / 440) - tuning_cents / 100).astype(int), 12)

    band = (freq >= MIN_HZ) & (freq <= MAX_HZ)
    bins, pc = k[band], pcs(freq[band])
    hb, hp, hw = [], [], []
    for kh, w in enumerate(HARMONIC_WEIGHTS, start=1):
        f0 = freq / kh
        sel = (f0 >= MIN_HZ) & (f0 <= MAX_HZ) & (freq <= HARMONIC_MAX_HZ)
        hb.append(k[sel]); hp.append(pcs(f0[sel])); hw.append(np.full(sel.sum(), w))
    hb, hp, hw = np.concatenate(hb), np.concatenate(hp), np.concatenate(hw)

    sums, frames = np.zeros((3, 12)), 0
    for start in range(0, len(x) - FRAME + 1, hop):
        frame = x[start:start + FRAME]
        if np.sqrt(np.mean(frame ** 2)) < MIN_RMS:
            continue
        mag = np.abs(np.fft.rfft(frame * window))[1:FRAME // 2]          # mag[i] is bin k = i + 1
        p = mag ** EXPONENT
        app = np.bincount(pc, weights=p[bins - 1], minlength=12)
        har = np.bincount(hp, weights=p[hb - 1] * hw, minlength=12)
        m_in, left, right = mag[bins - 1], mag[bins - 2], mag[bins]
        peak = np.bincount(pc, weights=np.where((m_in > left) & (m_in >= right), m_in ** EXPONENT, 0.0), minlength=12)
        if app.sum() <= 0:
            continue
        for i, c in enumerate((app, har, peak)):
            if c.sum() > 0:
                sums[i] += c / c.sum()
        frames += 1
    return sums, frames


def _scores(hist, major, minor):
    """Pearson r of the histogram against all 24 rotated profiles: {(tonic, mode): r}."""
    out = {}
    for mode, profile in (("major", major), ("minor", minor)):
        for tonic in range(12):
            rotated = [profile[(p - tonic) % 12] for p in range(12)]   # transposition = rotation
            out[(tonic, mode)] = float(np.corrcoef(hist, rotated)[0, 1])
    return out


def key_name(tonic, mode):
    return f"{(MAJOR_NAMES if mode == 'major' else MINOR_NAMES)[tonic]} {mode}"


def estimate(hist, profiles=PROFILES):
    """Consensus estimate over all profile sets.

    Returns a dict: ranked [(mean_r, tonic, mode, name)], per_set {set: (r, name)},
    agreement (sets agreeing with the consensus winner), n_sets, confident.
    """
    per_set_scores = {n: _scores(hist, maj, mnr) for n, (maj, mnr) in profiles.items()}
    keys = list(next(iter(per_set_scores.values())))
    mean_r = {k: float(np.mean([s[k] for s in per_set_scores.values()])) for k in keys}
    ranked = sorted(((r, k[0], k[1], key_name(*k)) for k, r in mean_r.items()), reverse=True)
    best = (ranked[0][1], ranked[0][2])

    per_set = {}
    for n, s in per_set_scores.items():
        k = max(s, key=s.get)
        per_set[n] = (s[k], key_name(*k), k)
    agreement = sum(1 for v in per_set.values() if v[2] == best)
    confident = agreement >= MIN_AGREEMENT and ranked[0][0] >= MIN_MEAN_R
    return {"ranked": ranked, "per_set": per_set, "agreement": agreement,
            "n_sets": len(per_set), "confident": confident}


# --- learned key model (tools/learn_profiles.py: softmax regression on GTZAN dev+val histograms, 2026-12-16) ---
# score(key) = w[mode] . (12*roll(h, -tonic) - 1) + bias[mode], h normalized to sum 1; probability = softmax over 24 keys.
LEARNED_MAJOR = np.array([2.445838, -1.436349, 0.414951, -0.835345, 1.278593, -0.109106, -1.544688, 2.049036, -0.812698, 0.467317, -2.049305, 0.131755])
LEARNED_MINOR = np.array([2.259801, -0.814771, -0.593309, 1.218888, -0.572937, -0.060725, -0.556533, 1.816734, -0.938750, -1.151452, -0.056077, -0.550868])
LEARNED_BIAS = (float(-0.608394), float(0.608394))
MIN_PROBABILITY = 0.4        # "confident" when the winning key's probability reaches this (cross-validated on dev)


def learned_probabilities(hist):
    h = np.asarray(hist, dtype=float)
    x = h / h.sum() * 12 - 1
    logit = np.array([np.roll(x, -t) @ LEARNED_MAJOR + LEARNED_BIAS[0] for t in range(12)]
                     + [np.roll(x, -t) @ LEARNED_MINOR + LEARNED_BIAS[1] for t in range(12)])
    p = np.exp(logit - logit.max())
    return p / p.sum()


# --- production model (tools/final_mlp.py; weights in tools/data/model_mlp.npz, exported to Swift by tools/export_swift_model.py) ---
# Input: the three front-end histograms, each normalized to sum 1 and centred (12 h - 1), rotated so the candidate tonic is
# first, concatenated (36 numbers a). Per mode m: logit = b[m] + w[m].a + v[m] . tanh(U[m] a + c[m]); softmax over 24 keys.
import os as _os
_MLP = np.load(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data", "model_mlp.npz"))
MLP_W, MLP_B, MLP_U, MLP_C, MLP_V = (_MLP[k] for k in ("w", "b", "U", "c", "v"))


def mlp_probabilities(hists):
    """hists: three 12-bin histograms (app, harmonic, peak), any scale. Returns 24 probabilities (0-11 major, 12-23 minor)."""
    xs = [np.asarray(h, dtype=float) / np.sum(h) * 12 - 1 for h in hists]
    logit = np.zeros(24)
    for t in range(12):
        a = np.concatenate([np.roll(x, -t) for x in xs])
        for mode in (0, 1):
            logit[t + 12 * mode] = (MLP_B[mode] + MLP_W[mode] @ a
                                    + MLP_V[mode] @ np.tanh(MLP_U[mode] @ a + MLP_C[mode]))
    p = np.exp(logit - logit.max())
    return p / p.sum()


def estimate_app(hist, hist3=None, profiles=PROFILES):
    """What the watch app reports: the model's probabilities decide; the symbolic profile sets only vote.

    hist: the 12-bin app histogram (used for the votes). hist3: (app, harmonic, peak) histograms from histogram3();
    without it the app histogram stands in for all three (old logged sessions only have that one).
    Same return shape as estimate(); ranked scores are probabilities.
    """
    vote = estimate(hist, profiles)
    p = mlp_probabilities(hist3 if hist3 is not None else (hist, hist, hist))
    keys = [(t, "major") for t in range(12)] + [(t, "minor") for t in range(12)]
    ranked = sorted(((float(p[i]), k[0], k[1], key_name(*k)) for i, k in enumerate(keys)), reverse=True)
    best = (ranked[0][1], ranked[0][2])
    agreement = sum(1 for v in vote["per_set"].values() if v[2] == best)
    return {"ranked": ranked, "per_set": vote["per_set"], "agreement": agreement,
            "n_sets": vote["n_sets"], "confident": ranked[0][0] >= MIN_PROBABILITY}
