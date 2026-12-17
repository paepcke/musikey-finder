#!/usr/bin/env python3
"""Second-stage experiments on the GTZAN splits, with the new front end (|X|^1.5, 100-800 Hz) as the base:

  1. tuning estimation (does correcting for a detuned recording help?)
  2. a major/minor bias (does nudging the score of minor keys cut the parallel-key errors?)
  3. confidence thresholds (how often is the "confident" flag right, and at what coverage?)

    tools/sweep_tuning_mode.py                  # dev split, with 5-fold spreads (explore here)
    tools/sweep_tuning_mode.py --split val      # validation, for the few settings chosen on dev (logged)
    tools/sweep_tuning_mode.py --split test --final-test

Same split discipline as tools/sweep_cv.py: val and test use is logged to tools/data/split_uses.log.
"""
import argparse
import csv
import datetime as dt
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import musikey_ref as m         # noqa: E402
import sweep_cv as sc           # noqa: E402

FRAME, LO, HI, POWER = 8192, 100.0, 800.0, 1.5
TUNINGS = list(range(-40, 41, 10))
TUNING_MODES = ["none", "circular", "bestfit"]
BIASES = [-0.04, -0.02, -0.01, 0.0, 0.01, 0.02, 0.04]


def fold_t(mag, sr, tuning_cents):
    k = np.arange(1, FRAME // 2)
    freq = k * sr / FRAME
    band = (freq >= LO) & (freq <= HI)
    pc = np.mod(np.rint(69 + 12 * np.log2(freq[band] / 440) - tuning_cents / 100).astype(int), 12)
    onehot = np.zeros((band.sum(), 12))
    onehot[np.arange(band.sum()), pc] = 1
    chroma = mag[:, k[band]] @ onehot
    chroma /= chroma.sum(axis=1, keepdims=True)
    return chroma.sum(axis=0)


def circular_tuning(mag, sr):
    """Tuning offset in cents from the mean spectrum: circular mean of each bin's distance to the nearest semitone."""
    k = np.arange(1, FRAME // 2)
    freq = k * sr / FRAME
    band = (freq >= 200) & (freq <= HI)
    midi = 69 + 12 * np.log2(freq[band] / 440)
    spec = (mag[:, k[band]] ** 2).mean(axis=0)
    z = (spec * np.exp(2j * np.pi * (midi - np.rint(midi)))).sum()
    return float(np.angle(z) / (2 * np.pi) * 100)


def scores(h):
    """-> (24 mean scores dict {(tonic, mode): r}, per-set winners)."""
    per = [m._scores(h, maj, mnr) for maj, mnr in m.PROFILES.values()]
    mean = {k: float(np.mean([s[k] for s in per])) for k in per[0]}
    winners = [max(s, key=s.get) for s in per]
    return mean, winners


def decide(h, bias=0.0):
    mean, winners = scores(h)
    adj = {k: r + (bias if k[1] == "minor" else 0.0) for k, r in mean.items()}
    best = max(adj, key=adj.get)
    agree = sum(1 for w in winners if w == best)
    return best, agree, mean[best]


def one_track(args):
    row, seconds = args
    x, sr = g.load_wav(g.GTZAN / row["wav"], 0.0, seconds)
    mag = sc.spectrum(x, FRAME)
    if mag is None:
        return row, None
    mag = mag ** POWER
    hists = {"none": fold_t(mag, sr, 0.0)}
    t_circ = circular_tuning(mag, sr)
    hists["circular"] = fold_t(mag, sr, t_circ)
    best_t = max(TUNINGS, key=lambda t: max(scores(fold_t(mag, sr, t))[0].values()))
    hists["bestfit"] = fold_t(mag, sr, best_t)
    return row, {"hists": hists, "t_circ": t_circ, "t_best": best_t}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=["dev", "val", "test"], default="dev")
    ap.add_argument("--final-test", action="store_true")
    ap.add_argument("--seconds", type=float, default=20.0)
    a = ap.parse_args()
    if a.split == "test" and not a.final_test:
        sys.exit("The test split is for one final measurement. Add --final-test if that is what this is.")
    split = {r["wav"]: r for r in csv.DictReader(open(sc.SPLITS, encoding="utf-8"))}
    manifest = [r for r in csv.DictReader(open(g.GTZAN / "manifest.csv", encoding="utf-8"))
                if split[r["wav"]]["split"] == a.split]
    if a.split != "dev":
        with open(sc.USE_LOG, "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now().isoformat(timespec='seconds')}\tsplit={a.split}\ttuning/mode/confidence\n")
    with Pool() as pool:
        data = [d for d in pool.map(one_track, [(r, a.seconds) for r in manifest], chunksize=4) if d[1]]
    n = len(data)
    folds = np.array([int(split[r["wav"]]["fold"]) if a.split == "dev" else 0 for r, _ in data])
    labeled = np.array([bool(r["key"]) for r, _ in data])
    visal = np.array([int(r["visal_relmajor_pc"]) for r, _ in data])
    print(f"{a.split}: {n} gold tracks ({labeled.sum()} with a major/minor label)\n")

    def evaluate(variant, bias=0.0, with_conf=False):
        sc_ = np.full(n, np.nan)
        fam = np.zeros(n, dtype=bool)
        rel = [None] * n
        agree = np.zeros(n, dtype=int)
        r_best = np.zeros(n)
        for i, (row, d) in enumerate(data):
            found, ag, rb = decide(d["hists"][variant], bias)
            agree[i], r_best[i] = ag, rb
            ft, fm = found
            fam[i] = (ft if fm == "major" else (ft + 3) % 12) == visal[i]
            if labeled[i]:
                rel[i] = g.relation(found, (g.PC[row["tonic"]], row["mode"]))
                sc_[i] = g.MIREX[rel[i]]
        return sc_, fam, rel, agree, r_best

    def fold_sd(sc_):
        return np.std([np.nanmean(sc_[folds == k]) for k in range(5)], ddof=1) if a.split == "dev" else float("nan")

    # ---- 1. tuning
    print("1. TUNING ESTIMATION   (estimated offsets, cents: circular mean / best-fit)")
    tc = np.array([d["t_circ"] for _, d in data])
    tb = np.array([d["t_best"] for _, d in data])
    print(f"   |circular| > 20 cents on {100 * np.mean(np.abs(tc) > 20):.0f}% of tracks; "
          f"|best-fit| >= 20 on {100 * np.mean(np.abs(tb) >= 20):.0f}%")
    base_sc, *_ = evaluate("none")
    print(f"   {'mode':10s} {'MIREX':>6s} {'fold sd':>8s} {'fam%':>6s} {'d vs none':>10s} {'z':>5s}")
    for variant in TUNING_MODES:
        s_, fam, *_ = evaluate(variant)
        diff = (s_ - base_sc)[labeled]
        d, z = diff.mean(), (diff.mean() / (diff.std(ddof=1) / np.sqrt(len(diff))) if diff.std() > 0 else float("nan"))
        print(f"   {variant:10s} {np.nanmean(s_):6.3f} {fold_sd(s_):8.3f} {100 * fam.mean():6.1f} {d:10.3f} {z:5.1f}")

    # ---- 2. mode bias (with no tuning correction)
    print("\n2. MINOR-KEY BIAS   (added to every minor key's mean r)")
    print(f"   {'bias':>6s} {'MIREX':>6s} {'fold sd':>8s} {'exact%':>7s} {'fam%':>6s}   exact fifth relative parallel other")
    for bias in BIASES:
        s_, fam, rel, *_ = evaluate("none", bias)
        c = Counter(r for r in rel if r)
        ex = 100 * c["exact"] / labeled.sum()
        print(f"   {bias:6.2f} {np.nanmean(s_):6.3f} {fold_sd(s_):8.3f} {ex:7.1f} {100 * fam.mean():6.1f}   "
              f"{c['exact']:5d} {c['fifth']:5d} {c['relative']:8d} {c['parallel']:8d} {c['other']:5d}")

    # ---- 3. confidence thresholds (base front end, no bias)
    print("\n3. CONFIDENCE THRESHOLDS   (a track is 'confident' when agreement >= A and mean r >= R)")
    s_, fam, rel, agree, rb = evaluate("none")
    ex = np.array([r == "exact" for r in rel])
    print(f"   all tracks: exact {100 * ex[labeled].mean():.1f}%, MIREX {np.nanmean(s_):.3f}")
    print(f"   {'A':>2s} {'R':>5s} {'coverage':>9s} {'exact% conf':>12s} {'MIREX conf':>11s} {'exact% unsure':>14s}")
    for A in (1, 2, 3):
        for R in (0.4, 0.5, 0.6, 0.7, 0.8):
            conf = (agree >= A) & (rb >= R) & labeled
            uns = (~((agree >= A) & (rb >= R))) & labeled
            if conf.sum() < 5:
                continue
            print(f"   {A:2d} {R:5.2f} {100 * conf.sum() / labeled.sum():8.1f}% {100 * ex[conf].mean():12.1f} "
                  f"{np.nanmean(s_[conf]):11.3f} {(100 * ex[uns].mean()) if uns.sum() else float('nan'):14.1f}")

    # ---- 4. harmonic spill: a note's 3rd/5th/7th harmonics land on pitch classes +7/+4/+10 semitones above it
    print("\n4. HARMONIC SPILL SUBTRACTION   h' = max(h - a*roll(h,7) - b*roll(h,4) - c*roll(h,10), 0)")
    ref_sc, *_ = evaluate("none")
    rows4 = []
    base_hists = [d["hists"]["none"] for _, d in data]
    for al in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5):
        for be in (0.0, 0.05, 0.1, 0.2):
            for ga in (0.0, 0.05, 0.1):
                sc2 = np.full(n, np.nan)
                fam2 = np.zeros(n, dtype=bool)
                rel2 = [None] * n
                for i, ((row, _), h) in enumerate(zip(data, base_hists)):
                    h2 = np.maximum(h - al * np.roll(h, 7) - be * np.roll(h, 4) - ga * np.roll(h, 10), 0)
                    if h2.sum() <= 0:
                        continue
                    found, _, _ = decide(h2)
                    ft, fm = found
                    fam2[i] = (ft if fm == "major" else (ft + 3) % 12) == visal[i]
                    if labeled[i]:
                        rel2[i] = g.relation(found, (g.PC[row["tonic"]], row["mode"]))
                        sc2[i] = g.MIREX[rel2[i]]
                diff = (sc2 - ref_sc)[labeled]
                z = diff.mean() / (diff.std(ddof=1) / np.sqrt(len(diff))) if diff.std() > 0 else float("nan")
                c = Counter(r for r in rel2 if r)
                rows4.append((np.nanmean(sc2), fold_sd(sc2), 100 * fam2.mean(), diff.mean(), z, al, be, ga, c))
    rows4.sort(key=lambda r: -r[0])
    print(f"   {'a':>4s} {'b':>5s} {'c':>5s} {'MIREX':>6s} {'fold sd':>8s} {'fam%':>6s} {'d vs none':>10s} {'z':>5s}   fifth relative parallel other")
    for mir, sd, fam, d, z, al, be, ga, c in rows4[:12]:
        print(f"   {al:4.2f} {be:5.2f} {ga:5.2f} {mir:6.3f} {sd:8.3f} {fam:6.1f} {d:10.3f} {z:5.1f}   "
              f"{c['fifth']:5d} {c['relative']:8d} {c['parallel']:8d} {c['other']:5d}")


if __name__ == "__main__":
    main()
