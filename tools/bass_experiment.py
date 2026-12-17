#!/usr/bin/env python3
"""Does a separate bass-band pitch-class histogram help? DEV split only, 5-fold CV.

The model gets two 12-number histograms: the usual 100-800 Hz one and a bass-band one (own frequency band,
own FFT length). Per mode it learns 12 weights for each, tonic-aligned:
    logit(key) = w_mode . rot(h_main) + v_mode . rot(h_bass) + b_mode
Variants differ in the bass band. 'main only' is the shipped design (should reproduce about 0.702).

Run from the project root:  python tools/bass_experiment.py
"""
import csv
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import learn_profiles as lp     # noqa: E402
import sweep_cv as sc           # noqa: E402

BANDS = {                       # name: (low Hz, high Hz, FFT length)
    "bass 40-250 (16k)": (40, 250, 16384),
    "bass 70-250 (16k)": (70, 250, 16384),
    "bass 70-250 (8k)": (70, 250, 8192),
    "bass 70-400 (8k)": (70, 400, 8192),
}
POWER = 1.5


def bass_hists(args):
    row, seconds = args
    x, sr = g.load_wav(g.GTZAN / row["wav"], 0.0, seconds)
    out = {}
    for name, (lo, hi, frame) in BANDS.items():
        mag = sc.spectrum(x, frame)
        if mag is None:
            out[name] = None
            continue
        k = np.arange(1, frame // 2)
        freq = k * sr / frame
        band = (freq >= lo) & (freq <= hi)
        pc = np.mod(np.rint(69 + 12 * np.log2(freq[band] / 440)).astype(int), 12)
        onehot = np.zeros((band.sum(), 12))
        onehot[np.arange(band.sum()), pc] = 1
        ch = (mag[:, k[band]] ** POWER) @ onehot
        s = ch.sum(1, keepdims=True)
        ch = ch[s[:, 0] > 0] / s[s[:, 0] > 0]          # per-frame normalization, as in the app
        h = ch.sum(0)
        out[name] = h / h.sum()
    return out


def fit(Hs, labels, lam=0.01, iters=2500, lr=1.0):
    """Hs: list of feature blocks, each (n, 12). Weights: (2 modes, 12 * blocks)."""
    n = len(labels)
    blocks = [np.asarray(h) * 12 - 1 for h in Hs]
    A = np.concatenate([np.stack([np.roll(X, -t, axis=1) for t in range(12)], axis=1) for X in blocks], axis=2)
    y = np.array([t + (12 if md == "minor" else 0) for t, md in labels])
    W, b = np.zeros((2, A.shape[2])), np.zeros(2)
    for _ in range(iters):
        logit = np.concatenate([A @ W[0] + b[0], A @ W[1] + b[1]], axis=1)
        logit -= logit.max(1, keepdims=True)
        P = np.exp(logit)
        P /= P.sum(1, keepdims=True)
        P[np.arange(n), y] -= 1
        P /= n
        for k in (0, 1):
            W[k] -= lr * (np.einsum("it,itf->f", P[:, 12 * k:12 * k + 12], A) + lam * W[k])
            b[k] -= lr * P[:, 12 * k:12 * k + 12].sum()
    return W, b


def predict(model, hs):
    W, b = model
    xs = [np.asarray(h) * 12 - 1 for h in hs]
    out = []
    for k in (0, 1):
        for t in range(12):
            out.append(sum(np.roll(x, -t) @ W[k][12 * i:12 * i + 12] for i, x in enumerate(xs)) + b[k])
    i = int(np.argmax(out))
    return i % 12, "major" if i < 12 else "minor"


def main():
    split = {r["wav"]: r for r in csv.DictReader(open(sc.SPLITS, encoding="utf-8"))}
    man = [r for r in csv.DictReader(open(g.GTZAN / "manifest.csv", encoding="utf-8"))
           if split[r["wav"]]["split"] == "dev" and r["key"]]
    with Pool() as pool:
        main_h = pool.map(lp.hist_track, [(r, 20.0) for r in man])
        bass_h = pool.map(bass_hists, [(r, 20.0) for r in man])
    ok = [i for i in range(len(man)) if main_h[i] is not None and all(v is not None for v in bass_h[i].values())]
    rows = [main_h[i] for i in ok]                      # (row, h)
    Hm = np.array([h for _, h in rows])
    Hb = {name: np.array([bass_h[i][name] for i in ok]) for name in BANDS}
    L = [(g.PC[r["tonic"]], r["mode"]) for r, _ in rows]
    fold = np.array([int(split[r["wav"]]["fold"]) for r, _ in rows])
    print(f"dev: {len(rows)} mode-labeled tracks")

    variants = {"main only": None}
    variants.update({name: name for name in BANDS})
    variants["bass 70-250 (8k) only"] = "only"
    found = {k: [None] * len(rows) for k in variants}
    for f in range(5):
        tr = np.where(fold != f)[0]
        te = np.where(fold == f)[0]
        for name, band in variants.items():
            if band is None:
                blocks = lambda idx: [Hm[idx]]                           # noqa: E731
            elif band == "only":
                blocks = lambda idx: [Hb["bass 70-250 (8k)"][idx]]       # noqa: E731
            else:
                blocks = lambda idx, band=band: [Hm[idx], Hb[band][idx]]  # noqa: E731
            model = fit(blocks(tr), [L[i] for i in tr])
            bl = blocks(te)
            for j, i in enumerate(te):
                found[name][i] = predict(model, [b[j] for b in bl])
    base_s, _ = lp.score(rows, found["main only"])
    print(f"\n{'variant':24} {'MIREX':>6} {'exact%':>7} {'d vs main':>10} {'z':>5}   exact/fifth/relative/parallel/other")
    for name in variants:
        s, e = lp.score(rows, found[name])
        d = s - base_s
        z = d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if d.std() > 0 else float("nan")
        rel = [g.relation(f, l) for f, l in zip(found[name], L)]
        counts = "/".join(str(sum(r == k for r in rel)) for k in ("exact", "fifth", "relative", "parallel", "other"))
        print(f"{name:24} {s.mean():6.3f} {100 * e.mean():7.1f} {d.mean():+10.3f} {z:5.1f}   {counts}")


if __name__ == "__main__":
    main()
