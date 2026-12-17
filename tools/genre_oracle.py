#!/usr/bin/env python3
"""Does knowing the genre help key estimation? Oracle experiment on the DEV split only (5-fold CV).

The true genre is given to the model, which is the best case: a real app would first have to guess the genre.
If even this does not beat the shared softmax model, genre-specific models are not worth building.

Variants (all tonic-aligned softmax regression, like tools/learn_profiles.py):
  shared      one model for everything (the shipped design)
  +bias       shared weights plus a per-genre, per-mode bias (10 x 2 extra numbers)
  hier L      shared weights plus a per-genre weight offset, shrunk toward zero with L2 strength L (stable for L<1)
  separate    one model per genre, trained on that genre's tracks only

Run from the project root:  python tools/genre_oracle.py
Touches only the dev split; the validation and test splits are not read.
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

GENRES = ["blues", "classical", "country", "disco", "hiphop", "jazz", "metal", "pop", "reggae", "rock"]


def fit(H, labels, gi, lam=0.01, lam_d=None, genre_bias=False, iters=2500, lr=1.0):
    """lam_d None: no per-genre weight offsets. genre_bias: add per-genre mode bias."""
    n = len(H)
    X = np.asarray(H) * 12 - 1
    A = np.stack([np.roll(X, -t, axis=1) for t in range(12)], axis=1)          # (n, 12 tonics, 12)
    y = np.array([t + (12 if md == "minor" else 0) for t, md in labels])
    gi = np.asarray(gi)
    W, b = np.zeros((2, 12)), np.zeros(2)
    D, Bg = np.zeros((10, 2, 12)), np.zeros((10, 2))
    for _ in range(iters):
        Ws = W[None] + D[gi]                                                    # (n, 2, 12)
        lo = [np.einsum("itf,if->it", A, Ws[:, k]) + b[k] + (Bg[gi, k][:, None] if genre_bias else 0) for k in (0, 1)]
        logit = np.concatenate(lo, axis=1)
        logit -= logit.max(axis=1, keepdims=True)
        P = np.exp(logit)
        P /= P.sum(axis=1, keepdims=True)
        P[np.arange(n), y] -= 1
        P /= n
        for k in (0, 1):
            Pk = P[:, 12 * k:12 * k + 12]
            gW_i = np.einsum("it,itf->if", Pk, A)                               # per-sample weight gradient
            W[k] -= lr * (gW_i.sum(0) + lam * W[k])
            b[k] -= lr * Pk.sum()
            if lam_d is not None:
                gD = np.zeros((10, 12))
                np.add.at(gD, gi, gW_i)
                D[:, k] -= lr * (gD + lam_d * D[:, k])
            if genre_bias:
                gB = np.zeros(10)
                np.add.at(gB, gi, Pk.sum(1))
                Bg[:, k] -= lr * (gB + lam_d_bias * Bg[:, k])
    return W, b, D, Bg


lam_d_bias = 0.05


def predict(model, h, g_idx, genre_bias):
    W, b, D, Bg = model
    x = h * 12 - 1
    out = []
    for k in (0, 1):
        w = W[k] + D[g_idx, k]
        out += [np.roll(x, -t) @ w + b[k] + (Bg[g_idx, k] if genre_bias else 0) for t in range(12)]
    i = int(np.argmax(out))
    return i % 12, "major" if i < 12 else "minor"


def main():
    split = {r["wav"]: r for r in csv.DictReader(open(sc.SPLITS, encoding="utf-8"))}
    man = [r for r in csv.DictReader(open(g.GTZAN / "manifest.csv", encoding="utf-8"))
           if split[r["wav"]]["split"] == "dev" and r["key"]]
    with Pool() as pool:
        data = [d for d in pool.map(lp.hist_track, [(r, 20.0) for r in man]) if d]
    fold = np.array([int(split[r["wav"]]["fold"]) for r, _ in data])
    gidx = np.array([GENRES.index(r["genre"]) for r, _ in data])
    H = [h for _, h in data]
    L = [(g.PC[r["tonic"]], r["mode"]) for r, _ in data]
    print(f"dev: {len(data)} mode-labeled tracks; genre counts:",
          {GENRES[i]: int((gidx == i).sum()) for i in range(10)})

    variants = {
        "shared": dict(),
        "+genre bias": dict(genre_bias=True, lam_d=None),
        "hier L=0.5": dict(lam_d=0.5),
        "hier L=0.2": dict(lam_d=0.2),
        "hier L=0.05": dict(lam_d=0.05),
        "hier L=0.01": dict(lam_d=0.01),
        "separate": None,
    }
    found = {k: [None] * len(data) for k in variants}
    for f in range(5):
        tr = np.where(fold != f)[0]
        te = np.where(fold == f)[0]
        for name, kw in variants.items():
            if kw is None:      # separate model per genre
                models = {}
                for gi_ in sorted(set(gidx)):
                    idx = [i for i in tr if gidx[i] == gi_]
                    models[gi_] = lp.softmax_fit([H[i] for i in idx], [L[i] for i in idx], lam=lp.LAM)
                for i in te:
                    found[name][i] = lp.softmax_predict(models[gidx[i]], H[i])
            else:
                model = fit([H[i] for i in tr], [L[i] for i in tr], gidx[tr], **kw)
                for i in te:
                    found[name][i] = predict(model, H[i], gidx[i], kw.get("genre_bias", False))
    rows = data
    base_s, base_e = lp.score(rows, found["shared"])
    print(f"\n{'variant':14} {'MIREX':>6} {'exact%':>7} {'d vs shared':>12} {'z':>5}")
    for name in variants:
        s, e = lp.score(rows, found[name])
        d = s - base_s
        z = d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if d.std() > 0 else float("nan")
        print(f"{name:14} {s.mean():6.3f} {100 * e.mean():7.1f} {d.mean():+12.3f} {z:5.1f}")
    print("\nper genre MIREX: shared -> best oracle variant")
    for gi_, gname in enumerate(GENRES):
        m_ = gidx == gi_
        if not m_.any():
            continue
        a = base_s[m_].mean()
        cand = {n: lp.score([rows[i] for i in np.where(m_)[0]], [found[n][i] for i in np.where(m_)[0]])[0].mean()
                for n in variants if n != "shared"}
        bn = max(cand, key=cand.get)
        print(f"  {gname:10} n={m_.sum():3d}  shared {a:.3f}   best {bn} {cand[bn]:.3f}")


if __name__ == "__main__":
    main()
