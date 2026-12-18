#!/usr/bin/env python3
"""Compare front ends and segment layouts with artist-grouped 5-fold CV on cached features (no test splits).

Uses tools/data/features.npz (tools/extract_features.py). Pool: GTZAN gold dev+val and FMAK train+val. Every config is
a tonic-tied softmax model; channels (variants x segments) are rotated together; optional hidden layer.

    python tools/feature_cv.py            # list the configs
    python tools/feature_cv.py 0 3 5      # run these configs
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import nonlinear_cv as nl       # noqa: E402

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "tools" / "data"

# name, variants, layout ("all" = 20 s histogram, "seg" = four 5 s segments), hidden units, lam, lam_h
CONFIGS = [
    ("v0 20s linear (shipped)", ["v0"], "all", 0, 0.01, 0),
    ("cqt 20s linear", ["cqt"], "all", 0, 0.01, 0),
    ("harm 20s linear", ["harm"], "all", 0, 0.01, 0),
    ("peak 20s linear", ["peak"], "all", 0, 0.01, 0),
    ("v0+cqt 20s linear", ["v0", "cqt"], "all", 0, 0.01, 0),
    ("v0+cqt+harm+peak 20s linear", ["v0", "cqt", "harm", "peak"], "all", 0, 0.01, 0),
    ("v0 4seg linear", ["v0"], "seg", 0, 0.01, 0),
    ("v0 4seg linear lam .1", ["v0"], "seg", 0, 0.1, 0),
    ("v0 20s +hidden16", ["v0"], "all", 16, 0.01, 0.001),
    ("v0 4seg +hidden16", ["v0"], "seg", 16, 0.01, 0.001),
    ("cqt 4seg linear", ["cqt"], "seg", 0, 0.01, 0),
    ("harm 4seg linear", ["harm"], "seg", 0, 0.01, 0),
    ("4 variants 20s +hidden16", ["v0", "cqt", "harm", "peak"], "all", 16, 0.01, 0.001),
    ("v0+harm+peak 20s linear", ["v0", "harm", "peak"], "all", 0, 0.01, 0),
    ("v0+harm+peak 20s +hidden16", ["v0", "harm", "peak"], "all", 16, 0.01, 0.001),
    ("v0+harm+peak 4seg linear lam .1", ["v0", "harm", "peak"], "seg", 0, 0.1, 0),
    ("v0+harm+peak 20s +hidden8", ["v0", "harm", "peak"], "all", 8, 0.01, 0.001),
    ("v0+harm+peak 20s +hidden16 wd .0003", ["v0", "harm", "peak"], "all", 16, 0.01, 0.0003),
    ("v0+harm+peak 20s +hidden16 wd .003", ["v0", "harm", "peak"], "all", 16, 0.01, 0.003),
    ("v0+harm+peak 20s +hidden32", ["v0", "harm", "peak"], "all", 32, 0.01, 0.001),
]


def channels(z, variants, layout):
    seg, cnt = z["seg"], z["cnt"]
    vi = [list(z["variants"]).index(v) for v in variants]
    chans = []
    for v in vi:
        if layout == "all":
            h = seg[:, v].sum(axis=1) / np.maximum(cnt.sum(axis=1), 1)[:, None]
            chans.append(12 * h - 1)
        else:
            for s in range(4):
                h = np.where(cnt[:, s:s + 1] > 0, seg[:, v, s] / np.maximum(cnt[:, s:s + 1], 1), 1 / 12)
                chans.append(12 * h - 1)
    X = np.stack(chans, axis=1)                                                  # (n, C, 12)
    return np.concatenate([np.roll(X, -t, axis=2)[:, None] for t in range(12)], axis=1).reshape(len(X), 12, -1)


def main():
    z = np.load(DATA / "features.npz")
    sp, ds = z["split"], z["dataset"]
    use = ((ds == 0) & np.isin(sp, ["dev", "val"])) | ((ds == 1) & np.isin(sp, ["train", "val"]))
    z = {k: z[k][use] for k in z.files if k != "variants"} | {"variants": np.load(DATA / "features.npz")["variants"]}
    y = np.array([t + (12 if str(m) == "minor" else 0) for t, m in zip(z["tonic"], z["mode"])])
    src = z["dataset"]
    rng = np.random.default_rng(20261217)
    groups = np.unique(z["group"])
    gfold = dict(zip(groups, rng.integers(0, 5, len(groups))))
    fold = np.array([gfold[x] for x in z["group"]])
    if len(sys.argv) == 1:
        for i, c in enumerate(CONFIGS):
            print(i, c[0])
        return
    print(f"{len(y)} tracks ({(src == 0).sum()} GTZAN, {(src == 1).sum()} FMAK)\n")
    base = None
    cache = DATA / "feature_cv_base.npy"
    if cache.exists():
        base = np.load(cache)
    print(f"{'config':32s} {'MIREX':>6s} {'exact%':>7s} {'FMAK':>6s} {'GTZAN':>6s} {'d vs shipped':>12s} {'z':>5s}", flush=True)
    for i in map(int, sys.argv[1:]):
        name, variants, layout, hid, lam, lam_h = CONFIGS[i]
        A = channels(z, variants, layout)
        pred = np.zeros(len(y), dtype=int)
        for k in range(5):
            tr, te = fold != k, fold == k
            P = nl.fit(A[tr], y[tr], hid, lam, lam_h)
            pred[te] = nl.predict(P, A[te], hid).argmax(axis=1)
        s = np.array([g.MIREX[g.relation((p % 12, "major" if p < 12 else "minor"), (t % 12, "major" if t < 12 else "minor"))]
                      for p, t in zip(pred, y)])
        if i == 0:
            np.save(cache, s)
            base = s
        d = s - base if base is not None else np.zeros_like(s)
        zz = d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if d.std() > 0 else float("nan")
        print(f"{name:32s} {s.mean():6.3f} {100 * (pred == y).mean():7.1f} {s[src == 1].mean():6.3f} {s[src == 0].mean():6.3f} "
              f"{d.mean():+12.3f} {zz:5.1f}", flush=True)


if __name__ == "__main__":
    main()
