#!/usr/bin/env python3
"""Evaluate the shipped key model on FMAKv2 (test_music/fmak), and cache each track's histogram.

The shipped model was trained on GTZAN only, so FMAK is a clean out-of-domain test: different music (Free Music Archive),
different annotator, nothing from it used for training or choices. Run it ONCE for that purpose (each run is logged in
tools/data/split_uses.log); the cached histograms (tools/data/fmak_hist.npz) are for later training experiments.

    python tools/eval_fmak.py                      # all tracks, first 20 s (what the app hears)
    python tools/eval_fmak.py --limit 200          # quick smoke test (not logged)
    python tools/eval_fmak.py --offset 5 --seconds 20

Reports exact / MIREX, the confidence flag, per-genre and per-mode breakdowns, and the baselines that matter:
uniform random guessing (MIREX 0.104, exact 1/24) and "always answer the most frequent key in the data".
"""
import argparse
import csv
import datetime as dt
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import musikey_ref as m         # noqa: E402

REPO = Path(__file__).resolve().parent.parent
FMAK = REPO / "test_music" / "fmak"
DATA = REPO / "tools" / "data"


def run_one(args):
    row, offset, seconds = args
    try:
        x, sr = g.load_wav(FMAK / row["wav"], offset, seconds)
    except Exception as e:                                              # noqa: BLE001
        return row, None, f"read failed: {e}"
    m.SR = float(sr)
    m.FRAME = 16384 if sr >= 32000 else 8192
    sums, frames = m.histogram3(x)
    hist = sums[0]
    if frames < 3:
        return row, None, "too quiet"
    e = m.estimate_app(hist, tuple(sums))
    r, tonic, mode, name = e["ranked"][0]
    return row, {"found": (tonic, mode), "name": name, "p": r, "agree": e["agreement"],
                 "confident": e["confident"], "hist": np.asarray(hist, dtype=float),
                 "votes": {k: v[2] for k, v in e["per_set"].items()}}, ""


def mirex_mean(pairs):
    return float(np.mean([g.MIREX[g.relation(f, r)] for f, r in pairs])) if pairs else float("nan")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offset", type=float, default=0.0)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default=str(DATA / "fmak_eval.csv"))
    ap.add_argument("--hist", default=str(DATA / "fmak_hist.npz"))
    ap.add_argument("--no-log", action="store_true", help="do not record this run as a use of the out-of-domain test")
    a = ap.parse_args()

    rows = list(csv.DictReader(open(FMAK / "manifest.csv", encoding="utf-8")))
    if a.limit:
        rows = rows[:a.limit]
    print(f"{len(rows)} FMAK tracks, window {a.offset:g}-{a.offset + a.seconds:g} s")
    with Pool() as pool:
        results = pool.map(run_one, [(r, a.offset, a.seconds) for r in rows], chunksize=16)

    ok, bad = [], []
    for row, res, why in results:
        (ok if res else bad).append((row, res) if res else (row["wav"], why))
    if bad:
        print(f"{len(bad)} tracks skipped, e.g. {bad[:3]}")

    ref = lambda row: (g.PC[row["tonic"]], row["mode"])                   # noqa: E731
    pairs = [(res["found"], ref(row)) for row, res in ok]
    n = len(ok)
    rel = Counter(g.relation(f, r) for f, r in pairs)
    exact = rel["exact"] / n
    print(f"\nALL  n={n}  exact {100 * exact:.1f}%  MIREX {mirex_mean(pairs):.3f}")
    print("relations:", ", ".join(f"{k} {rel[k]} ({100 * rel[k] / n:.1f}%)" for k in g.MIREX))
    conf = [(res["found"], ref(row)) for row, res in ok if res["confident"]]
    if conf:
        print(f"confident (p >= {m.MIN_PROBABILITY}): {len(conf)} ({100 * len(conf) / n:.1f}%)  "
              f"exact {100 * np.mean([f == r for f, r in conf]):.1f}%  MIREX {mirex_mean(conf):.3f}")
    uns = [(res["found"], ref(row)) for row, res in ok if not res["confident"]]
    if uns:
        print(f"unsure:   {len(uns)}  exact {100 * np.mean([f == r for f, r in uns]):.1f}%  MIREX {mirex_mean(uns):.3f}")

    # baselines
    freq = Counter(ref(row) for row, _ in ok)
    top, cnt = freq.most_common(1)[0]
    const = mirex_mean([(top, ref(row)) for row, _ in ok])
    print(f"\nbaselines: uniform random guess exact {100 / 24:.1f}%, MIREX 0.104;  "
          f"always '{list(g.PC)[top[0]]} {top[1]}' exact {100 * cnt / n:.1f}%, MIREX {const:.3f}")

    # per mode and per genre
    for title, keyf in (("mode", lambda row: row["mode"]), ("genre", lambda row: row["genre"])):
        print(f"\nby {title}:")
        groups = defaultdict(list)
        for row, res in ok:
            groups[keyf(row)].append((res["found"], ref(row)))
        for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            print(f"  {k:22s} n={len(v):4d}  exact {100 * np.mean([f == r for f, r in v]):5.1f}%  MIREX {mirex_mean(v):.3f}")
    fm = Counter((ref(row)[1], res["found"][1]) for row, res in ok)
    print("\nmode confusion (true -> found):",
          ", ".join(f"{t}->{f} {c}" for (t, f), c in sorted(fm.items())))
    print("single profile sets, MIREX:",
          ", ".join(f"{k} {np.mean([g.MIREX[g.relation(res['votes'][k], ref(row))] for row, res in ok]):.3f}"
                    for k in ok[0][1]["votes"]))

    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["wav", "fma_id", "genre", "reference", "found", "relation", "p", "votes", "confident"])
        for row, res in ok:
            w.writerow([row["wav"], row["fma_id"], row["genre"], row["key"], res["name"],
                        g.relation(res["found"], ref(row)), f"{res['p']:.3f}", res["agree"], int(res["confident"])])
    np.savez_compressed(a.hist, hist=np.stack([r["hist"] for _, r in ok]),
                        fma_id=np.array([int(row["fma_id"]) for row, _ in ok]),
                        tonic=np.array([g.PC[row["tonic"]] for row, _ in ok]),
                        mode=np.array([row["mode"] for row, _ in ok]),
                        genre=np.array([row["genre"] for row, _ in ok]))
    print(f"\nper-track results: {a.out}\nhistograms: {a.hist}")
    if not a.limit and not a.no_log:
        with open(DATA / "split_uses.log", "a") as f:
            f.write(f"{dt.datetime.now().isoformat(timespec='seconds')}\tsplit=fmak-out-of-domain\teval_fmak\n")


if __name__ == "__main__":
    main()
