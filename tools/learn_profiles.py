#!/usr/bin/env python3
"""Learn key profiles from GTZAN audio histograms, with proper cross-validation.

Two learned models, both with only ~24 parameters (tonic-aligned, so one weight vector per mode):
  template : the mean tonic-aligned histogram of the training tracks of each mode, scored by Pearson correlation
             like the other profile sets (so it can join the vote)
  softmax  : a 24-way softmax regression, score(tonic, mode) = w_mode . roll(h, -tonic) + b_mode

    tools/learn_profiles.py                      # 5-fold cross-validation on DEV, compares against the app's vote
    tools/learn_profiles.py --eval-split val     # train on all of dev, evaluate on validation (logged)
    tools/learn_profiles.py --eval-split test --final-test
    tools/learn_profiles.py --print              # train on all of dev and print the template profiles

Front end: |X|^1.5, 100-800 Hz, 8192-sample frames at 22 kHz (the settings chosen on dev + validation).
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
import musikey_ref as m         # noqa: E402
import sweep_cv as sc           # noqa: E402
import sweep_tuning_mode as st  # noqa: E402


LAM = 1e-2     # softmax L2 strength (the CV sweep over 1e-3..1 picked the default)


def hist_track(args):
    row, seconds = args
    x, sr = g.load_wav(g.GTZAN / row["wav"], 0.0, seconds)
    mag = sc.spectrum(x, st.FRAME)
    if mag is None:
        return None
    h = st.fold_t(mag ** st.POWER, sr, 0.0)
    return row, h / h.sum()


def template_fit(H, labels):
    maj = np.mean([np.roll(h, -t) for h, (t, md) in zip(H, labels) if md == "major"], axis=0)
    mnr = np.mean([np.roll(h, -t) for h, (t, md) in zip(H, labels) if md == "minor"], axis=0)
    return maj, mnr


def softmax_fit(H, labels, lam=1e-2, iters=2500, lr=1.0):
    n = len(H)
    X = np.asarray(H) * 12 - 1
    A = np.stack([np.roll(X, -t, axis=1) for t in range(12)], axis=1)        # (n, tonic, 12)
    y = np.array([t + (12 if md == "minor" else 0) for t, md in labels])
    W, b = np.zeros((2, 12)), np.zeros(2)
    for _ in range(iters):
        logit = np.concatenate([A @ W[0] + b[0], A @ W[1] + b[1]], axis=1)
        logit -= logit.max(axis=1, keepdims=True)
        P = np.exp(logit)
        P /= P.sum(axis=1, keepdims=True)
        D = P.copy()
        D[np.arange(n), y] -= 1
        D /= n
        W[0] -= lr * (np.einsum("it,itf->f", D[:, :12], A) + lam * W[0])
        W[1] -= lr * (np.einsum("it,itf->f", D[:, 12:], A) + lam * W[1])
        b[0] -= lr * D[:, :12].sum()
        b[1] -= lr * D[:, 12:].sum()
    return W, b


def softmax_predict(model, h):
    W, b = model
    x = h * 12 - 1
    logit = np.concatenate([[np.roll(x, -t) @ W[0] + b[0] for t in range(12)],
                            [np.roll(x, -t) @ W[1] + b[1] for t in range(12)]])
    i = int(np.argmax(logit))
    return i % 12, "major" if i < 12 else "minor"


def softmax_probs(model, h):
    W, b = model
    x = h * 12 - 1
    logit = np.concatenate([[np.roll(x, -t) @ W[0] + b[0] for t in range(12)],
                            [np.roll(x, -t) @ W[1] + b[1] for t in range(12)]])
    p = np.exp(logit - logit.max())
    return p / p.sum()


def found_of(h, profiles):
    e = m.estimate(h, profiles)
    return e["ranked"][0][1], e["ranked"][0][2]


def method_results(train, test):
    """-> {method: [found per test track]}"""
    Htr = [h for _, h in train]
    ltr = [(g.PC[r["tonic"]], r["mode"]) for r, _ in train]
    tmpl = template_fit(Htr, ltr)
    model = softmax_fit(Htr, ltr, lam=LAM)
    sym = dict(m.PROFILES)
    with_t = dict(sym, gtzan=tmpl)
    out = {k: [] for k in ("vote (app today)", "template alone", "vote + template", "temperley + template", "softmax")}
    for _, h in test:
        out["vote (app today)"].append(found_of(h, sym))
        out["template alone"].append(found_of(h, {"gtzan": tmpl}))
        out["vote + template"].append(found_of(h, with_t))
        out["temperley + template"].append(found_of(h, {"temperley": sym["temperley"], "gtzan": tmpl}))
        out["softmax"].append(softmax_predict(model, h))
    return out, tmpl, model


def score(rows, found):
    s = np.array([g.MIREX[g.relation(f, (g.PC[r["tonic"]], r["mode"]))] for (r, _), f in zip(rows, found)])
    ex = np.array([g.relation(f, (g.PC[r["tonic"]], r["mode"])) == "exact" for (r, _), f in zip(rows, found)])
    return s, ex


def main():
    global LAM
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--eval-split", choices=["val", "test"])
    ap.add_argument("--final-test", action="store_true")
    ap.add_argument("--print", action="store_true")
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--train", default="dev", help="splits to train on for --eval-split/--print, e.g. dev,val")
    ap.add_argument("--lam", type=float, help="softmax L2 strength (default %g)" % LAM)
    a = ap.parse_args()
    if a.lam is not None:
        LAM = a.lam
    if a.eval_split == "test" and not a.final_test:
        sys.exit("The test split is for one final measurement. Add --final-test if that is what this is.")
    split = {r["wav"]: r for r in csv.DictReader(open(sc.SPLITS, encoding="utf-8"))}
    manifest = list(csv.DictReader(open(g.GTZAN / "manifest.csv", encoding="utf-8")))

    def load(which):
        rows = [r for r in manifest if split[r["wav"]]["split"] == which and r["key"]]    # mode-labeled gold only
        with Pool() as pool:
            return [d for d in pool.map(hist_track, [(r, a.seconds) for r in rows], chunksize=4) if d]

    dev = load("dev")
    print(f"dev: {len(dev)} mode-labeled gold tracks")
    train_all = list(dev)
    for extra in [x for x in a.train.split(",") if x != "dev"]:
        if extra == "test":
            sys.exit("Refusing to train on the test split.")
        train_all += load(extra)
    if a.train != "dev":
        print(f"training set for --eval-split/--print: {a.train} ({len(train_all)} tracks)")
    if a.print or not a.eval_split:
        pass
    if a.eval_split:
        with open(sc.USE_LOG, "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now().isoformat(timespec='seconds')}\tsplit={a.eval_split}\tlearn_profiles\n")
        test = load(a.eval_split)
        res, _, _ = method_results(train_all, test)
        base_s, _ = score(test, res["vote (app today)"])
        print(f"\ntrained on all dev, evaluated on {a.eval_split} ({len(test)} tracks)")
        print(f"{'method':24s} {'MIREX':>6s} {'exact%':>7s} {'d vs vote':>10s} {'z':>5s}")
        for k, v in res.items():
            s, ex = score(test, v)
            d = s - base_s
            z = d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if d.std() > 0 else float("nan")
            print(f"{k:24s} {s.mean():6.3f} {100 * ex.mean():7.1f} {d.mean():10.3f} {z:5.1f}")
    else:
        folds = np.array([int(split[r["wav"]]["fold"]) for r, _ in dev])
        per = {}
        calib = []          # (p_max, MIREX, exact, vote agrees with softmax) per held-out track
        for k in range(5):
            train = [d for d, f in zip(dev, folds) if f != k]
            test = [d for d, f in zip(dev, folds) if f == k]
            res, _, model = method_results(train, test)
            for (r, h), fs, fv in zip(test, res["softmax"], res["vote (app today)"]):
                p = softmax_probs(model, h)
                rel = g.relation(fs, (g.PC[r["tonic"]], r["mode"]))
                calib.append((p.max(), g.MIREX[rel], rel == "exact", fs == fv))
            for name, found in res.items():
                s, ex = score(test, found)
                per.setdefault(name, []).append(s)
        base = np.concatenate(per["vote (app today)"])
        print("\n5-fold cross-validation on dev (each fold's model never saw its own tracks)")
        print(f"{'method':24s} {'MIREX':>6s} {'fold sd':>8s} {'d vs vote':>10s} {'z':>5s}")
        for name, arrs in per.items():
            allv = np.concatenate(arrs)
            d = allv - base
            z = d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if d.std() > 0 else float("nan")
            print(f"{name:24s} {allv.mean():6.3f} {np.std([x.mean() for x in arrs], ddof=1):8.3f} "
                  f"{d.mean():10.3f} {z:5.1f}")
    if not a.eval_split:
        c = np.array(calib, dtype=float)
        print("\nConfidence from the softmax probability of the winning key (cross-validated, dev):")
        print(f"   {'p >=':>5s} {'coverage':>9s} {'exact% conf':>12s} {'MIREX conf':>11s} {'exact% unsure':>14s}")
        for t in (0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
            conf = c[:, 0] >= t
            uns = ~conf
            print(f"   {t:5.2f} {100 * conf.mean():8.1f}% {100 * c[conf, 2].mean():12.1f} {c[conf, 1].mean():11.3f} "
                  f"{(100 * c[uns, 2].mean()) if uns.sum() else float('nan'):14.1f}")
        agree = c[:, 3] == 1
        print(f"   softmax and the old vote pick the same key on {100 * agree.mean():.0f}% of tracks: "
              f"exact {100 * c[agree, 2].mean():.1f}% when they agree, {100 * c[~agree, 2].mean():.1f}% when not")
    if a.print:
        Htr = [h for _, h in train_all]
        ltr = [(g.PC[r["tonic"]], r["mode"]) for r, _ in train_all]
        maj, mnr = template_fit(Htr, ltr)
        print("\ntemplate profiles trained on all of dev (tonic first):")
        print("major", ", ".join(f"{v:.4f}" for v in maj))
        print("minor", ", ".join(f"{v:.4f}" for v in mnr))
        W, b = softmax_fit(Htr, ltr, lam=LAM)
        print("\nsoftmax weights trained on all of dev (score = w . (12*roll(h,-tonic) - 1) + bias):")
        print("major w", ", ".join(f"{v:.4f}" for v in W[0]), " bias", f"{b[0]:.4f}")
        print("minor w", ", ".join(f"{v:.4f}" for v in W[1]), " bias", f"{b[1]:.4f}")


if __name__ == "__main__":
    main()
