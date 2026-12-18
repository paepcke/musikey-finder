#!/usr/bin/env python3
"""Does adding FMAK training data help? Validation experiments (FMAK validation split only; no test splits here).

Training sets compared, all evaluated on the FMAK VALIDATION split (artist-disjoint from FMAK train):
  A  GTZAN only (dev+val gold, 575 tracks): the shipped model
  B  FMAK train only
  C  GTZAN + FMAK train (each track counts once)
For each, the softmax L2 strength lam is swept. Also reports the confidence table for the best config.

    python tools/train_fmak.py
    python tools/train_fmak.py --final     # config C, lam 0.01 (chosen on validation): FMAK test once, GTZAN test (2nd use)
"""
import argparse
import csv
import datetime as dt
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import learn_profiles as lp     # noqa: E402
import musikey_ref as m         # noqa: E402
import sweep_cv as sc           # noqa: E402

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "tools" / "data"
LAMS = (0.001, 0.01, 0.1)


def gtzan_hist(row):
    x, sr = g.load_wav(g.GTZAN / row["wav"], 0.0, 20.0)
    m.SR = float(sr)
    m.FRAME = 16384 if sr >= 32000 else 8192
    h, frames = m.histogram(x)
    return None if frames < 3 else np.asarray(h, dtype=float)


def load_gtzan():
    cache = DATA / "gtzan_hist.npz"
    if cache.exists():
        z = np.load(cache)
        return z["hist"], [(int(t), str(md)) for t, md in zip(z["tonic"], z["mode"])]
    split = {r["wav"]: r["split"] for r in csv.DictReader(open(sc.SPLITS, encoding="utf-8"))}
    rows = [r for r in csv.DictReader(open(g.GTZAN / "manifest.csv", encoding="utf-8"))
            if r["key"] and split[r["wav"]] in ("dev", "val")]
    with Pool() as pool:
        hs = pool.map(gtzan_hist, rows, chunksize=4)
    keep = [(r, h) for r, h in zip(rows, hs) if h is not None]
    H = np.stack([h for _, h in keep])
    tonic = np.array([g.PC[r["tonic"]] for r, _ in keep])
    mode = np.array([r["mode"] for r, _ in keep])
    np.savez_compressed(cache, hist=H, tonic=tonic, mode=mode, wav=np.array([r["wav"] for r, _ in keep]))
    return H, list(zip(tonic.tolist(), mode.tolist()))


def norm(H):
    return H / H.sum(axis=1, keepdims=True)


def scores(model, H, labels):
    s, ex, p = [], [], []
    for h, lab in zip(H, labels):
        pr = lp.softmax_probs(model, h)
        i = int(np.argmax(pr))
        found = (i % 12, "major" if i < 12 else "minor")
        rel = g.relation(found, lab)
        s.append(g.MIREX[rel]); ex.append(rel == "exact"); p.append(pr.max())
    return np.array(s), np.array(ex), np.array(p)


def final(Hg, lg, Hf, lf, fsplit):
    """Config chosen on validation: GTZAN dev+val + FMAK train+val, lam 0.01. Each test split used once, logged."""
    lam = 0.01
    tv = np.isin(fsplit, ("train", "val"))
    te = fsplit == "test"
    shipped = lp.softmax_fit(Hg, lg, lam=lam)
    Hn, ln = np.vstack([Hg, Hf[tv]]), lg + [l for l, k in zip(lf, tv) if k]
    new = lp.softmax_fit(Hn, ln, lam=lam)
    # sanity on data never in either training set's selection: model B (FMAK train only) on GTZAN dev+val
    Bm = lp.softmax_fit(Hf[fsplit == "train"], [l for l, k in zip(lf, fsplit == "train") if k], lam=lam)
    s_a, ex_a, _ = scores(shipped, Hg, lg)
    s_b, ex_b, _ = scores(Bm, Hg, lg)
    print(f"GTZAN dev+val (575): shipped model (trained on it, optimistic) {s_a.mean():.3f}; "
          f"FMAK-train-only model (never saw GTZAN) {s_b.mean():.3f} exact {100 * ex_b.mean():.1f}%")
    with open(DATA / "split_uses.log", "a") as f:
        f.write(f"{dt.datetime.now().isoformat(timespec='seconds')}\tsplit=fmak-test\ttrain_fmak --final\n")
    Ht, lt = Hf[te], [l for l, k in zip(lf, te) if k]
    s0, e0, _ = scores(shipped, Ht, lt)
    s1, e1, p1 = scores(new, Ht, lt)
    d = s1 - s0
    print(f"\nFMAK TEST ({te.sum()} tracks, artist-disjoint):")
    print(f"  shipped (GTZAN only)      MIREX {s0.mean():.3f}  exact {100 * e0.mean():.1f}%")
    print(f"  GTZAN + FMAK train+val    MIREX {s1.mean():.3f}  exact {100 * e1.mean():.1f}%   "
          f"(+{d.mean():.3f}, paired z {d.mean() / (d.std(ddof=1) / np.sqrt(len(d))):.1f})")
    for t in (0.3, 0.4, 0.5):
        c = p1 >= t
        print(f"  new model, p >= {t}: coverage {100 * c.mean():.1f}%  exact {100 * e1[c].mean():.1f}%  "
              f"unsure exact {100 * e1[~c].mean():.1f}%")
    # secondary: GTZAN test, second use (the first was the shipped-model measurement)
    split = {r["wav"]: r["split"] for r in csv.DictReader(open(sc.SPLITS, encoding="utf-8"))}
    rows = [r for r in csv.DictReader(open(g.GTZAN / "manifest.csv", encoding="utf-8"))
            if r["key"] and split[r["wav"]] == "test"]
    with Pool() as pool:
        hs = pool.map(gtzan_hist, rows, chunksize=4)
    keep = [(r, h) for r, h in zip(rows, hs) if h is not None]
    Hx, lx = norm(np.stack([h for _, h in keep])), [(g.PC[r["tonic"]], r["mode"]) for r, _ in keep]
    with open(DATA / "split_uses.log", "a") as f:
        f.write(f"{dt.datetime.now().isoformat(timespec='seconds')}\tsplit=test\ttrain_fmak --final (2nd GTZAN test use)\n")
    sa, ea, _ = scores(shipped, Hx, lx)
    sb, eb, _ = scores(new, Hx, lx)
    d = sb - sa
    print(f"\nGTZAN TEST ({len(Hx)} tracks, second use, secondary check):")
    print(f"  shipped  MIREX {sa.mean():.3f}  exact {100 * ea.mean():.1f}%")
    print(f"  new      MIREX {sb.mean():.3f}  exact {100 * eb.mean():.1f}%   ({d.mean():+.3f}, paired z "
          f"{d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if d.std() > 0 else float('nan'):.1f})")
    W, b = new
    print("\nnew model weights (score = w . (12*roll(h,-tonic) - 1) + bias):")
    print("major w", ", ".join(f"{v:.4f}" for v in W[0]), " bias", f"{b[0]:.4f}")
    print("minor w", ", ".join(f"{v:.4f}" for v in W[1]), " bias", f"{b[1]:.4f}")
    np.savez(DATA / "model_gtzan_fmak.npz", W=W, b=b)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--final", action="store_true")
    a = ap.parse_args()
    z = np.load(DATA / "fmak_hist.npz")
    sp = {int(r["fma_id"]): r["split"] for r in csv.DictReader(open(DATA / "fmak_splits.csv", encoding="utf-8"))}
    fsplit = np.array([sp[int(i)] for i in z["fma_id"]])
    Hf = norm(z["hist"])
    lf = [(int(t), str(md)) for t, md in zip(z["tonic"], z["mode"])]
    Hg, lg = load_gtzan()
    Hg = norm(Hg)
    tr = fsplit == "train"
    va = fsplit == "val"
    Hv, lv = Hf[va], [l for l, k in zip(lf, va) if k]
    Htr, ltr = Hf[tr], [l for l, k in zip(lf, tr) if k]
    print(f"GTZAN gold dev+val {len(Hg)}, FMAK train {tr.sum()}, FMAK val {va.sum()}\n")
    if a.final:
        return final(Hg, lg, Hf, lf, fsplit)

    sets = {"A GTZAN only": (Hg, lg), "B FMAK train only": (Htr, ltr),
            "C GTZAN + FMAK train": (np.vstack([Hg, Htr]), lg + ltr)}
    res = {}
    print(f"{'training set':24s} {'lam':>6s} {'MIREX':>6s} {'exact%':>7s}")
    for name, (H, lab) in sets.items():
        for lam in LAMS:
            model = lp.softmax_fit(H, lab, lam=lam)
            s, ex, p = scores(model, Hv, lv)
            res[(name, lam)] = (s, ex, p, model)
            print(f"{name:24s} {lam:6g} {s.mean():6.3f} {100 * ex.mean():7.1f}")
    base = res[("A GTZAN only", 0.01)][0]
    best = max(res, key=lambda k: res[k][0].mean())
    s, ex, p, model = res[best]
    d = s - base
    z_ = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
    print(f"\nbest on FMAK val: {best}  MIREX {s.mean():.3f} vs shipped {base.mean():.3f}  (+{d.mean():.3f}, paired z {z_:.1f})")
    print("\nconfidence (winning probability p) for the best config, FMAK val:")
    print(f"   {'p >=':>5s} {'coverage':>9s} {'exact% conf':>12s} {'MIREX conf':>11s} {'exact% unsure':>14s}")
    for t in (0.0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        c = p >= t
        u = ~c
        print(f"   {t:5.2f} {100 * c.mean():8.1f}% {100 * ex[c].mean():12.1f} {s[c].mean():11.3f} "
              f"{(100 * ex[u].mean()) if u.any() else float('nan'):14.1f}")
    W, b = model
    print("\nbest model weights (score = w . (12*roll(h,-tonic) - 1) + bias):")
    print("major w", ", ".join(f"{v:.4f}" for v in W[0]), " bias", f"{b[0]:.4f}")
    print("minor w", ", ".join(f"{v:.4f}" for v in W[1]), " bias", f"{b[1]:.4f}")


if __name__ == "__main__":
    main()
