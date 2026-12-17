#!/usr/bin/env python3
"""Disciplined parameter sweep of the chroma front end, using the fixed GTZAN splits.

Run from the repository root with the conda env active:

    tools/sweep_cv.py                       # explore on the DEV split: 5-fold mean +- sd, paired difference vs base
    tools/sweep_cv.py --configs shortlist   # a small hand-picked list (use for val/test)
    tools/sweep_cv.py --split val           # validation: for a shortlist you already chose on dev (logged)
    tools/sweep_cv.py --split test --final-test   # the held-out test: once, at the very end (logged)

Metrics, on gold tracks only (see tools/make_splits.py): MIREX on tracks with a major/minor label,
key-family (relative-major) hit rate on all gold tracks (classical included).
"d vs base" is the paired difference in per-track MIREX to the base configuration, with its standard error;
|z| >= 2 is the bar for calling an improvement real. Splits other than dev are logged to
tools/data/split_uses.log so we can see how often we looked.
"""
import argparse
import csv
import datetime as dt
import itertools
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import musikey_ref as m         # noqa: E402

SPLITS = g.REPO / "tools" / "data" / "gtzan_splits.csv"
USE_LOG = g.REPO / "tools" / "data" / "split_uses.log"
FRONTS = {"8k/100Hz": (8192, 100), "16k/50Hz": (16384, 50)}     # (FFT frame at 22 kHz, lowest Hz)
POWERS = (1.0, 1.5, 2.0)
HIGHS = (600, 700, 800, 900, 1000, 1200, 2000)
BASE = "8k/100Hz p1.0 hi2000"
SHORTLIST = [BASE, "8k/100Hz p1.0 hi800", "8k/100Hz p1.5 hi800", "8k/100Hz p1.5 hi1000",
             "8k/100Hz p1.5 hi1200", "8k/100Hz p2.0 hi800"]       # chosen from the dev results of 2026-12-16
VARIANTS = {"vote": list(m.PROFILES), "temperley": ["temperley"], "aarden": ["aarden"], "krumhansl": ["krumhansl"]}


def cfg_name(front, power, hi):
    return f"{front} p{power} hi{hi}"


ALL_CONFIGS = [cfg_name(f, p, h) for f, p, h in itertools.product(FRONTS, POWERS, HIGHS)]


def spectrum(x, frame):
    hop = frame // 2
    n = (len(x) - frame) // hop + 1
    if n < 3:
        return None
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    frames = x[idx]
    keep = np.sqrt((frames ** 2).mean(axis=1)) >= m.MIN_RMS
    if keep.sum() < 3:
        return None
    window = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(frame) / frame)
    return np.abs(np.fft.rfft(frames[keep] * window, axis=1))


def fold(mag, sr, frame, lo, hi):
    k = np.arange(1, frame // 2)
    freq = k * sr / frame
    band = (freq >= lo) & (freq <= hi)
    pc = np.mod(np.rint(69 + 12 * np.log2(freq[band] / 440)).astype(int), 12)
    onehot = np.zeros((band.sum(), 12))
    onehot[np.arange(band.sum()), pc] = 1
    chroma = mag[:, k[band]] @ onehot
    chroma /= chroma.sum(axis=1, keepdims=True)
    return chroma.sum(axis=0)


def one_track(args):
    row, seconds, wanted = args
    x, sr = g.load_wav(g.GTZAN / row["wav"], 0.0, seconds)
    out = {}
    for fname, (frame, lo) in FRONTS.items():
        if not any(c.startswith(fname) for c in wanted):
            continue
        mag = spectrum(x, frame)
        for power in POWERS:
            mp = None if mag is None else mag ** power
            for hi in HIGHS:
                name = cfg_name(fname, power, hi)
                if name not in wanted:
                    continue
                h = None if mp is None else fold(mp, sr, frame, lo, hi)
                for vname, sets in VARIANTS.items():
                    if h is None:
                        out[(name, vname)] = None
                    else:
                        e = m.estimate(h, {k: m.PROFILES[k] for k in sets})
                        out[(name, vname)] = (e["ranked"][0][1], e["ranked"][0][2])
    return row, out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=["dev", "val", "test"], default="dev")
    ap.add_argument("--configs", choices=["all", "shortlist"], default="all")
    ap.add_argument("--final-test", action="store_true", help="required for --split test")
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.split == "test" and not a.final_test:
        sys.exit("The test split is for one final measurement. Add --final-test if that is what this is.")
    if not SPLITS.exists():
        sys.exit("Run tools/make_splits.py first.")

    split = {r["wav"]: r for r in csv.DictReader(open(SPLITS, encoding="utf-8"))}
    manifest = [r for r in csv.DictReader(open(g.GTZAN / "manifest.csv", encoding="utf-8"))
                if split[r["wav"]]["split"] == a.split]
    wanted = set(SHORTLIST if a.configs == "shortlist" else ALL_CONFIGS)
    if a.split != "dev":
        with open(USE_LOG, "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now().isoformat(timespec='seconds')}\tsplit={a.split}\tconfigs={a.configs}\n")
    print(f"{a.split}: {len(manifest)} gold tracks, {len(wanted)} configurations x {len(VARIANTS)} scorings")

    with Pool() as pool:
        results = pool.map(one_track, [(r, a.seconds, wanted) for r in manifest], chunksize=4)

    n = len(results)
    folds = np.array([int(split[r["wav"]]["fold"]) if a.split == "dev" else 0 for r, _ in results])
    labeled = np.array([bool(r["key"]) for r, _ in results])
    visal = np.array([int(r["visal_relmajor_pc"]) for r, _ in results])
    table = []
    for cname in sorted(wanted):
        for vname in VARIANTS:
            score = np.full(n, np.nan)       # MIREX per labeled track
            exact = np.zeros(n, dtype=bool)
            fam = np.zeros(n, dtype=bool)
            for i, (row, out) in enumerate(results):
                found = out[(cname, vname)]
                if found is None:
                    score[i] = 0.0 if labeled[i] else np.nan
                    continue
                ft, fm = found
                fam[i] = (ft if fm == "major" else (ft + 3) % 12) == visal[i]
                if labeled[i]:
                    rel = g.relation(found, (g.PC[row["tonic"]], row["mode"]))
                    score[i] = g.MIREX[rel]
                    exact[i] = rel == "exact"
            table.append({"config": cname, "scoring": vname, "score": score, "exact": exact, "fam": fam})
    base = {t["scoring"]: t for t in table if t["config"] == BASE}

    def summarize(t):
        s = t["score"]
        ok = ~np.isnan(s)
        fold_means = [np.nanmean(s[folds == k]) for k in range(5)] if a.split == "dev" else [np.nan]
        d = z = float("nan")
        b = base.get(t["scoring"])
        if b is not None and t is not b:
            diff = (s - b["score"])[ok]
            d = diff.mean()
            z = d / (diff.std(ddof=1) / np.sqrt(len(diff)))
        return {"config": t["config"], "scoring": t["scoring"], "mirex": np.nanmean(s),
                "fold_sd": np.std(fold_means, ddof=1) if a.split == "dev" else float("nan"),
                "exact_pct": 100 * t["exact"][ok].mean(), "family_pct": 100 * t["fam"].mean(),
                "d_vs_base": d, "z": z}

    rows = [summarize(t) for t in table]
    rows.sort(key=lambda r: -r["mirex"])
    print(f"\n{'configuration':26s} {'scoring':10s} {'MIREX':>6s} {'fold sd':>8s} {'exact%':>7s} {'fam%':>6s} "
          f"{'d vs base':>10s} {'z':>6s}")
    shown = rows if a.configs == "shortlist" else rows[:a.top]
    for r in shown:
        print(f"{r['config']:26s} {r['scoring']:10s} {r['mirex']:6.3f} {r['fold_sd']:8.3f} {r['exact_pct']:7.1f} "
              f"{r['family_pct']:6.1f} {r['d_vs_base']:10.3f} {r['z']:6.1f}")
    print("\nbase for reference:")
    for r in rows:
        if r["config"] == BASE:
            print(f"{r['config']:26s} {r['scoring']:10s} {r['mirex']:6.3f} {r['fold_sd']:8.3f} "
                  f"{r['exact_pct']:7.1f} {r['family_pct']:6.1f}")
    if a.out:
        with open(a.out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"\nall rows: {a.out}")


if __name__ == "__main__":
    main()
