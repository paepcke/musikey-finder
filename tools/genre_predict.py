#!/usr/bin/env python3
"""Is a genre-aware key model realistic without knowing the genre in advance? DEV split only, 5-fold CV.

1. Genre classifier from cheap audio features (band energies, spectral shape, flux/onset statistics, sorted
   pitch-class histogram), trained and scored by 5-fold CV over all dev tracks.
2. Key model that uses the *predicted* genre: shared weights plus lightly shrunk per-genre offsets
   (tools/genre_oracle.py, "hier L=0.01"), with the genre classifier's probabilities blending the per-genre models
   ("soft"), or the single most probable genre ("hard"). Compared with the shared model and the true-genre oracle.

Run from the project root:  python tools/genre_predict.py
Only the dev split is read.
"""
import csv
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import genre_oracle as go       # noqa: E402
import learn_profiles as lp     # noqa: E402
import sweep_cv as sc           # noqa: E402

GENRES = go.GENRES
NFFT, HOP = 2048, 1024
EDGES = np.geomspace(60, 9000, 11)       # 10 log-spaced bands


def features(args):
    row, seconds = args
    x, sr = g.load_wav(g.GTZAN / row["wav"], 0.0, seconds)
    n = (len(x) - NFFT) // HOP
    if n < 20:
        return None
    win = np.hanning(NFFT)
    idx = np.arange(NFFT)[None, :] + HOP * np.arange(n)[:, None]
    frames = x[idx] * win
    mag = np.abs(np.fft.rfft(frames, axis=1))                       # (n, bins)
    freqs = np.fft.rfftfreq(NFFT, 1 / sr)
    rms = np.sqrt((frames ** 2).mean(1)) + 1e-9
    band = np.stack([mag[:, (freqs >= lo) & (freqs < hi)].sum(1) for lo, hi in zip(EDGES[:-1], EDGES[1:])], 1) + 1e-9
    lb = np.log(band)
    tot = mag.sum(1) + 1e-9
    centroid = (mag * freqs).sum(1) / tot
    cum = np.cumsum(mag, 1) / tot[:, None]
    rolloff = freqs[(cum < 0.85).sum(1).clip(max=len(freqs) - 1)]
    flat = np.exp(np.log(mag + 1e-9).mean(1)) / (mag.mean(1) + 1e-9)
    zcr = (np.diff(np.sign(frames), axis=1) != 0).mean(1)
    flux = np.maximum(np.diff(np.log1p(mag * 50), axis=0), 0).sum(1)
    fl = flux - flux.mean()
    ac = np.correlate(fl, fl, "full")[len(fl) - 1:]
    ac /= ac[0] + 1e-9
    fps = sr / HOP
    lo_lag, hi_lag = int(0.25 * fps), int(1.0 * fps)
    lag = lo_lag + int(np.argmax(ac[lo_lag:hi_lag]))
    peaks = ((flux[1:-1] > flux[:-2]) & (flux[1:-1] > flux[2:]) & (flux[1:-1] > flux.mean() + flux.std())).sum() / (n / fps)
    h = np.zeros(12)
    # pitch-class histogram, sorted (tonic-invariant): 100-800 Hz, |X|^1.5
    sel = (freqs >= 100) & (freqs <= 800)
    pc = np.round(12 * np.log2(freqs[sel] / 261.6256)).astype(int) % 12
    np.add.at(h, pc, (mag[:, sel] ** 1.5).sum(0))
    h = np.sort(h / h.sum())[::-1]
    f = np.concatenate([
        lb.mean(0) - lb.mean(), lb.std(0),
        [centroid.mean() / 1000, centroid.std() / 1000, rolloff.mean() / 1000, flat.mean(), zcr.mean(), zcr.std(),
         flux.mean(), flux.std() / (flux.mean() + 1e-9), np.log(rms).std(), np.log(rms.mean()),
         ac[lag], lag / fps, peaks],
        h])
    return f


def clf_fit(X, y, lam=0.1, iters=1500, lr=0.5):
    n, d = X.shape
    k = len(GENRES)
    W = np.zeros((d, k))
    b = np.zeros(k)
    Y = np.eye(k)[y]
    for _ in range(iters):
        z = X @ W + b
        z -= z.max(1, keepdims=True)
        P = np.exp(z)
        P /= P.sum(1, keepdims=True)
        D = (P - Y) / n
        W -= lr * (X.T @ D + lam * W)
        b -= lr * D.sum(0)
    return W, b


def clf_proba(model, X):
    W, b = model
    z = X @ W + b
    z -= z.max(1, keepdims=True)
    P = np.exp(z)
    return P / P.sum(1, keepdims=True)


def key_scores(model, h, genre_w):
    """Probability over the 24 keys, blending per-genre models with weights genre_w (len 10)."""
    W, b, D, Bg = model
    x = h * 12 - 1
    p = np.zeros(24)
    for gi in np.nonzero(genre_w > 1e-4)[0]:
        lg = []
        for k in (0, 1):
            w = W[k] + D[gi, k]
            lg += [np.roll(x, -t) @ w + b[k] for t in range(12)]
        lg = np.array(lg)
        e = np.exp(lg - lg.max())
        p += genre_w[gi] * e / e.sum()
    return p


def main():
    split = {r["wav"]: r for r in csv.DictReader(open(sc.SPLITS, encoding="utf-8"))}
    man = [r for r in csv.DictReader(open(g.GTZAN / "manifest.csv", encoding="utf-8")) if split[r["wav"]]["split"] == "dev"]
    with Pool() as pool:
        feats = pool.map(features, [(r, 20.0) for r in man])
        hists = pool.map(lp.hist_track, [(r, 20.0) for r in man])
    ok = [i for i in range(len(man)) if feats[i] is not None and hists[i] is not None]
    man = [man[i] for i in ok]
    F = np.array([feats[i] for i in ok])
    Hs = [hists[i][1] for i in ok]
    fold = np.array([int(split[r["wav"]]["fold"]) for r in man])
    gidx = np.array([GENRES.index(r["genre"]) for r in man])
    print(f"dev tracks with features: {len(man)}  ({F.shape[1]} features)")

    # ---- 1. genre classifier, CV
    P = np.zeros((len(man), 10))
    for f in range(5):
        tr, te = fold != f, fold == f
        mu, sd = F[tr].mean(0), F[tr].std(0) + 1e-9
        P[te] = clf_proba(clf_fit((F[tr] - mu) / sd, gidx[tr]), (F[te] - mu) / sd)
    pred = P.argmax(1)
    print(f"\ngenre accuracy (10 classes, 5-fold CV): {100 * (pred == gidx).mean():.1f}%   chance 10%")
    for i, gname in enumerate(GENRES):
        m_ = gidx == i
        wrong = np.bincount(pred[m_ & (pred != i)], minlength=10)
        top = ", ".join(f"{GENRES[j]} {wrong[j]}" for j in np.argsort(-wrong)[:2] if wrong[j])
        print(f"  {gname:10} {100 * (pred[m_] == i).mean():5.1f}%   confused with: {top}")

    # ---- 2. key model with predicted genre
    lab = np.array([bool(r["key"]) for r in man])
    kidx = np.where(lab)[0]
    rows = [(man[i], Hs[i]) for i in kidx]
    L = [(g.PC[man[i]["tonic"]], man[i]["mode"]) for i in kidx]
    found = {k: [None] * len(kidx) for k in ("shared", "oracle genre", "predicted genre (soft)", "predicted genre (hard)")}
    for f in range(5):
        trk = [j for j, i in enumerate(kidx) if fold[i] != f]
        tek = [j for j, i in enumerate(kidx) if fold[i] == f]
        model = go.fit([Hs[kidx[j]] for j in trk], [L[j] for j in trk], gidx[kidx[trk]], lam_d=0.01)
        shared = go.fit([Hs[kidx[j]] for j in trk], [L[j] for j in trk], gidx[kidx[trk]])
        for j in tek:
            i = kidx[j]
            h = Hs[i]
            onehot = np.eye(10)[gidx[i]]
            hard = np.eye(10)[pred[i]]
            for name, w, mdl in (("oracle genre", onehot, model), ("predicted genre (soft)", P[i], model),
                                 ("predicted genre (hard)", hard, model)):
                p = key_scores(mdl, h, w)
                k = int(p.argmax())
                found[name][j] = (k % 12, "major" if k < 12 else "minor")
            found["shared"][j] = go.predict(shared, h, 0, False)
    base_s, _ = lp.score(rows, found["shared"])
    print(f"\nkey estimation, {len(kidx)} mode-labeled dev tracks, 5-fold CV")
    print(f"{'variant':26} {'MIREX':>6} {'exact%':>7} {'d vs shared':>12} {'z':>5}")
    for name in found:
        s, e = lp.score(rows, found[name])
        d = s - base_s
        z = d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if d.std() > 0 else float("nan")
        print(f"{name:26} {s.mean():6.3f} {100 * e.mean():7.1f} {d.mean():+12.3f} {z:5.1f}")


if __name__ == "__main__":
    main()
