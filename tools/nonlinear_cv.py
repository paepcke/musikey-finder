#!/usr/bin/env python3
"""Linear softmax vs. linear + small hidden layer, tonic-tied, by artist-grouped 5-fold CV (no test splits touched).

score(tonic t, mode m) = w_m . x_t  +  v_m . tanh(U_m x_t + c_m)  +  b_m,   x_t = roll(12 h - 1, -t)
The hidden part is shared across the 12 tonics (so transposition-equivariance is kept); H = 0 is today's linear model.
Data: GTZAN dev+val gold (575, random folds) + FMAK train+val (4574, folds by artist). The FMAK and GTZAN test splits are not used.

    python tools/nonlinear_cv.py
"""
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import train_fmak as tf         # noqa: E402

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "tools" / "data"


def design(H):
    X = H * 12 - 1
    return np.stack([np.roll(X, -t, axis=1) for t in range(12)], axis=1)           # (n, tonic, 12)


def fit(A, y, hid, lam, lam_h, epochs=300, lr=0.03, seed=0):
    rng = np.random.default_rng(seed)
    n = len(A)
    P = {"w": np.zeros((2, A.shape[2])), "b": np.zeros(2)}
    if hid:
        P.update(U=rng.normal(0, 0.3, (2, hid, A.shape[2])), c=np.zeros((2, hid)), v=rng.normal(0, 0.1, (2, hid)))
    m1 = {k: np.zeros_like(v) for k, v in P.items()}
    m2 = {k: np.zeros_like(v) for k, v in P.items()}
    for ep in range(1, epochs + 1):
        logit, cache = forward(P, A, hid)
        logit -= logit.max(axis=1, keepdims=True)
        Pr = np.exp(logit)
        Pr /= Pr.sum(axis=1, keepdims=True)
        D = Pr
        D[np.arange(n), y] -= 1
        D /= n
        G = {k: np.zeros_like(v) for k, v in P.items()}
        for m in (0, 1):
            ds = D[:, 12 * m:12 * m + 12]                                          # (n, tonic)
            G["w"][m] = np.einsum("it,itf->f", ds, A) + lam * P["w"][m]
            G["b"][m] = ds.sum()
            if hid:
                Hh = cache[m]                                                      # (n, tonic, hid)
                G["v"][m] = np.einsum("it,ith->h", ds, Hh) + lam_h * P["v"][m]
                dZ = ds[..., None] * P["v"][m] * (1 - Hh ** 2)
                G["U"][m] = np.einsum("ith,itf->hf", dZ, A) + lam_h * P["U"][m]
                G["c"][m] = dZ.sum(axis=(0, 1))
        for k in P:                                                                # Adam
            m1[k] = 0.9 * m1[k] + 0.1 * G[k]
            m2[k] = 0.999 * m2[k] + 0.001 * G[k] ** 2
            P[k] -= lr * (m1[k] / (1 - 0.9 ** ep)) / (np.sqrt(m2[k] / (1 - 0.999 ** ep)) + 1e-8)
    return P


def forward(P, A, hid):
    outs, cache = [], []
    for m in (0, 1):
        s = A @ P["w"][m] + P["b"][m]
        if hid:
            Hh = np.tanh(A @ P["U"][m].T + P["c"][m])
            s = s + Hh @ P["v"][m]
            cache.append(Hh)
        outs.append(s)
    return np.concatenate(outs, axis=1), cache


def predict(P, A, hid):
    logit, _ = forward(P, A, hid)
    logit -= logit.max(axis=1, keepdims=True)
    Pr = np.exp(logit)
    return Pr / Pr.sum(axis=1, keepdims=True)


def main():
    z = np.load(DATA / "fmak_hist.npz")
    sp = {int(r["fma_id"]): r for r in csv.DictReader(open(DATA / "fmak_splits.csv", encoding="utf-8"))}
    keep = np.array([sp[int(i)]["split"] in ("train", "val") for i in z["fma_id"]])
    Hf = tf.norm(z["hist"])[keep]
    yf = np.array([int(t) + (12 if str(md) == "minor" else 0) for t, md in zip(z["tonic"][keep], z["mode"][keep])])
    art = np.array([int(sp[int(i)]["artist_id"]) for i in z["fma_id"][keep]])
    Hg, lg = tf.load_gtzan()
    Hg = tf.norm(Hg)
    yg = np.array([t + (12 if md == "minor" else 0) for t, md in lg])
    A = design(np.vstack([Hg, Hf]))
    y = np.concatenate([yg, yf])
    src = np.array([0] * len(yg) + [1] * len(yf))
    rng = np.random.default_rng(20261217)
    arts = np.unique(art)
    afold = dict(zip(arts, rng.integers(0, 5, len(arts))))
    fold = np.concatenate([rng.integers(0, 5, len(yg)), [afold[a] for a in art]])
    print(f"{len(y)} tracks ({len(yg)} GTZAN, {len(yf)} FMAK), 5 folds (FMAK by artist)\n")

    def mirex(pred, truth):
        out = []
        for p, t in zip(pred, truth):
            f = (p % 12, "major" if p < 12 else "minor")
            r = (t % 12, "major" if t < 12 else "minor")
            out.append(g.MIREX[g.relation(f, r)])
        return np.array(out)

    configs = [("linear", 0, 0.01, 0.0)]
    for hid in tuple(int(x) for x in (sys.argv[1] if len(sys.argv) > 1 else "4,8,16").split(",")):
        for lam_h in tuple(float(x) for x in (sys.argv[2] if len(sys.argv) > 2 else "0.001,0.01,0.1").split(",")):
            configs.append((f"+hidden {hid:2d}, wd {lam_h:g}", hid, 0.01, lam_h))
    res = {}
    print(f"{'config':26s} {'MIREX':>6s} {'exact%':>7s} {'FMAK':>6s} {'GTZAN':>6s} {'d vs linear':>12s} {'z':>5s}")
    for name, hid, lam, lam_h in configs:
        s = np.zeros(len(y))
        pr = np.zeros(len(y), dtype=int)
        for k in range(5):
            tr, te = fold != k, fold == k
            P = fit(A[tr], y[tr], hid, lam, lam_h)
            pr[te] = predict(P, A[te], hid).argmax(axis=1)
        s = mirex(pr, y)
        res[name] = s
        base = res["linear"]
        d = s - base
        zz = d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if d.std() > 0 else float("nan")
        print(f"{name:26s} {s.mean():6.3f} {100 * (pr == y).mean():7.1f} {s[src == 1].mean():6.3f} "
              f"{s[src == 0].mean():6.3f} {d.mean():+12.3f} {zz:5.1f}", flush=True)


if __name__ == "__main__":
    main()
