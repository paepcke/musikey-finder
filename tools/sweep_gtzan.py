#!/usr/bin/env python3
"""Parameter sweep for the chroma front end and the profile vote, scored on GTZAN (offline).

Run from the repository root with the conda env active:

    tools/sweep_gtzan.py                 # all configurations, 20 s of every track
    tools/sweep_gtzan.py --limit 200     # quick look

Each configuration changes how the 12-bin histogram is built (FFT length, band edges, magnitude compression);
every histogram is then scored four ways: the 3-set vote the app uses, and each profile set alone.
Metrics: MIREX over the tracks with a major/minor label, exact %, and key-family (relative-major) hit %
over all 1000 tracks. Results are also written to tools/data/sweep_results.csv.
"""
import argparse
import csv
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import musikey_ref as m         # noqa: E402

# name: (frame at 22 kHz, min Hz, max Hz, magnitude power)
CONFIGS = {
    "base (app today)":                  (8192, 100, 2000, 1.0),
    "max 1000 Hz":                       (8192, 100, 1000, 1.0),
    "max 800 Hz":                        (8192, 100, 800, 1.0),
    "max 600 Hz":                        (8192, 100, 600, 1.0),
    "min 50, max 1000, 16k":             (16384, 50, 1000, 1.0),
    "min 50, max 800, 16k":              (16384, 50, 800, 1.0),
    "power 1.5":                         (8192, 100, 2000, 1.5),
    "power 2":                           (8192, 100, 2000, 2.0),
    "power 1.5, max 1000":               (8192, 100, 1000, 1.5),
    "power 2, max 1000":                 (8192, 100, 1000, 2.0),
    "power 1.5, min 50, max 1000, 16k":  (16384, 50, 1000, 1.5),
    "power 2, min 50, max 1000, 16k":    (16384, 50, 1000, 2.0),
}
VARIANTS = {
    "vote (3 sets)": list(m.PROFILES),
    "krumhansl": ["krumhansl"],
    "temperley": ["temperley"],
    "aarden": ["aarden"],
}


def histogram(x, sr, frame, min_hz, max_hz, power):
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
    mag = np.abs(np.fft.rfft(frames[keep] * window, axis=1)) ** power
    k = np.arange(1, frame // 2)
    freq = k * sr / frame
    band = (freq >= min_hz) & (freq <= max_hz)
    pc = np.mod(np.rint(69 + 12 * np.log2(freq[band] / 440)).astype(int), 12)
    onehot = np.zeros((band.sum(), 12))
    onehot[np.arange(band.sum()), pc] = 1
    chroma = mag[:, k[band]] @ onehot
    chroma /= chroma.sum(axis=1, keepdims=True)
    return chroma.sum(axis=0)


def one_track(args):
    row, seconds = args
    x, sr = g.load_wav(g.GTZAN / row["wav"], 0.0, seconds)
    out = {}
    for cname, (frame, lo, hi, power) in CONFIGS.items():
        h = histogram(x, sr, frame, lo, hi, power)
        for vname, sets in VARIANTS.items():
            if h is None:
                out[(cname, vname)] = None
                continue
            e = m.estimate(h, {k: m.PROFILES[k] for k in sets})
            _, tonic, mode, _ = e["ranked"][0]
            out[(cname, vname)] = (tonic, mode)
    return row, out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--out", default=str(g.REPO / "tools" / "data" / "sweep_results.csv"))
    a = ap.parse_args()
    rows = list(csv.DictReader(open(g.GTZAN / "manifest.csv", encoding="utf-8")))
    if a.limit:
        rows = rows[:a.limit]
    with Pool() as pool:
        results = pool.map(one_track, [(r, a.seconds) for r in rows], chunksize=4)

    table = []
    for cname in CONFIGS:
        for vname in VARIANTS:
            w, ex, nl, fam, nf = 0.0, 0, 0, 0, 0
            for row, out in results:
                found = out[(cname, vname)]
                if found is None:
                    continue
                nf += 1
                ft, fm = found
                fam += (ft if fm == "major" else (ft + 3) % 12) == int(row["visal_relmajor_pc"])
                if row["key"]:
                    rel = g.relation(found, (g.PC[row["tonic"]], row["mode"]))
                    w += g.MIREX[rel]
                    ex += rel == "exact"
                    nl += 1
            table.append({"config": cname, "scoring": vname, "mirex": w / nl, "exact_pct": 100 * ex / nl,
                          "family_pct": 100 * fam / nf, "n_labeled": nl, "n": nf})
    print(f"{'configuration':36s} {'scoring':14s} {'MIREX':>6s} {'exact%':>7s} {'family%':>8s}")
    for r in table:
        print(f"{r['config']:36s} {r['scoring']:14s} {r['mirex']:6.3f} {r['exact_pct']:7.1f} {r['family_pct']:8.1f}")
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)
    best = max(table, key=lambda r: r["mirex"])
    print(f"\nbest MIREX: {best['config']} / {best['scoring']}  {best['mirex']:.3f}")
    print(f"results: {a.out}")


if __name__ == "__main__":
    main()
