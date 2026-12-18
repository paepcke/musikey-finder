#!/usr/bin/env python3
"""Train the candidate production model (v0 + harm + peak front ends, 16 hidden units) and measure it ONCE on the test splits.

Pool for training: GTZAN gold dev+val + FMAK train+val. Confidence threshold: chosen from cross-validated (out-of-fold)
probabilities on that pool, not from the test sets. Test splits (FMAK test 909 tracks, GTZAN test 143) are logged in
tools/data/split_uses.log. Weights are saved to tools/data/model_mlp.npz.

    python tools/final_mlp.py
"""
import datetime as dt
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import feature_cv as fc         # noqa: E402
import musikey_ref as m         # noqa: E402
import nonlinear_cv as nl       # noqa: E402

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "tools" / "data"
VARIANTS, HID, LAM, LAM_H = ["v0", "harm", "peak"], 16, 0.01, 0.001


def mirex_of(P, y):
    pred = P.argmax(axis=1)
    f = lambda i: (i % 12, "major" if i < 12 else "minor")                      # noqa: E731
    rel = [g.relation(f(p), f(t)) for p, t in zip(pred, y)]
    return np.array([g.MIREX[r] for r in rel]), np.array([r == "exact" for r in rel])


def main():
    z = np.load(DATA / "features.npz")
    sp, ds = z["split"], z["dataset"]
    pool = ((ds == 0) & np.isin(sp, ["dev", "val"])) | ((ds == 1) & np.isin(sp, ["train", "val"]))
    fm_test, gz_test = (ds == 1) & (sp == "test"), (ds == 0) & (sp == "test")
    zz = {k: z[k] for k in z.files}
    y = np.array([t + (12 if str(md) == "minor" else 0) for t, md in zip(zz["tonic"], zz["mode"])])
    A = fc.channels(zz, VARIANTS, "all")
    A0 = fc.channels(zz, ["v0"], "all")
    print(f"pool {pool.sum()} tracks; FMAK test {fm_test.sum()}, GTZAN test {gz_test.sum()}")

    # out-of-fold probabilities on the pool (for the threshold)
    rng = np.random.default_rng(20261217)
    groups = np.unique(zz["group"][pool])
    gf = dict(zip(groups, rng.integers(0, 5, len(groups))))
    idx = np.where(pool)[0]
    fold = np.array([gf[zz["group"][i]] for i in idx])
    oof = np.zeros((len(idx), 24))
    for k in range(5):
        P = nl.fit(A[idx[fold != k]], y[idx[fold != k]], HID, LAM, LAM_H)
        oof[fold == k] = nl.predict(P, A[idx[fold == k]], HID)
    s_o, e_o = mirex_of(oof, y[idx])
    pmax = oof.max(axis=1)
    print(f"\nout-of-fold on the pool: MIREX {s_o.mean():.3f}, exact {100 * e_o.mean():.1f}%")
    print(f"{'p >=':>6s} {'coverage':>9s} {'exact conf':>11s} {'MIREX conf':>11s} {'exact unsure':>13s}")
    for t in (0.0, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6):
        c = pmax >= t
        print(f"{t:6.2f} {100 * c.mean():8.1f}% {100 * e_o[c].mean():11.1f} {s_o[c].mean():11.3f} "
              f"{(100 * e_o[~c].mean()) if (~c).any() else float('nan'):13.1f}")

    # final model on the whole pool, then the tests (logged)
    P = nl.fit(A[pool], y[pool], HID, LAM, LAM_H)
    np.savez(DATA / "model_mlp.npz", **P)
    with open(DATA / "split_uses.log", "a") as f:
        stamp = dt.datetime.now().isoformat(timespec="seconds")
        f.write(f"{stamp}\tsplit=fmak-test\tfinal_mlp (2nd use)\n{stamp}\tsplit=test\tfinal_mlp (3rd GTZAN test use)\n")
    for name, mask in (("FMAK test", fm_test), ("GTZAN test", gz_test)):
        new = nl.predict(P, A[mask], HID)
        old = np.stack([m.learned_probabilities(h / h.sum()) for h in
                        (zz["seg"][mask][:, 0].sum(axis=1) / np.maximum(zz["cnt"][mask].sum(axis=1), 1)[:, None])])
        s1, e1 = mirex_of(new, y[mask])
        s0, e0 = mirex_of(old, y[mask])
        d = s1 - s0
        print(f"\n{name} ({mask.sum()} tracks): shipped MIREX {s0.mean():.3f} exact {100 * e0.mean():.1f}%   "
              f"new MIREX {s1.mean():.3f} exact {100 * e1.mean():.1f}%   ({d.mean():+.3f}, paired z "
              f"{d.mean() / (d.std(ddof=1) / np.sqrt(len(d))):.1f})")
        pm = new.max(axis=1)
        for t in (0.3, 0.4):
            c = pm >= t
            print(f"   new, p >= {t}: coverage {100 * c.mean():.1f}%  exact {100 * e1[c].mean():.1f}%  "
                  f"unsure exact {100 * e1[~c].mean():.1f}%")
        po = old.max(axis=1)
        c = po >= 0.4
        print(f"   shipped, p >= 0.4: coverage {100 * c.mean():.1f}%  exact {100 * e0[c].mean():.1f}%  "
              f"unsure exact {100 * e0[~c].mean():.1f}%")


if __name__ == "__main__":
    main()
