#!/usr/bin/env python3
"""Create the fixed GTZAN dev / validation / test split (written once, then committed).

    tools/make_splits.py            # writes tools/data/gtzan_splits.csv (refuses to overwrite unless --force)

Gold tracks: Lerch and VISAL agree on the key (so the major/minor label is trustworthy), plus all of classical
(VISAL labels only: relative-major key family, no mode). Everything else is "none" and never scored.
Per genre, tracks are shuffled with a fixed seed and assigned 60 % dev, 20 % val, 20 % test. Dev tracks also get
a cross-validation fold 0-4 (round robin), for stability estimates while exploring.
"""
import argparse
import csv
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MANIFEST = REPO / "test_music" / "gtzan" / "manifest.csv"
OUT = REPO / "tools" / "data" / "gtzan_splits.csv"
SEED = 20261216


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if OUT.exists() and not a.force:
        sys.exit(f"{OUT} exists. The split is meant to stay fixed; use --force only if you accept that "
                 "earlier test-set numbers no longer apply.")
    rows = list(csv.DictReader(open(MANIFEST, encoding="utf-8")))
    by_genre = defaultdict(list)
    for r in rows:
        gold = (r["key"] and r["agree"] == "1") or r["genre"] == "classical"
        if gold:
            by_genre[r["genre"]].append(r["wav"])
    rng = random.Random(SEED)
    assign = {}
    for genre in sorted(by_genre):
        wavs = sorted(by_genre[genre])
        rng.shuffle(wavs)
        n = len(wavs)
        n_test, n_val = round(0.2 * n), round(0.2 * n)
        for i, wav in enumerate(wavs):
            if i < n_test:
                assign[wav] = ("test", "")
            elif i < n_test + n_val:
                assign[wav] = ("val", "")
            else:
                assign[wav] = ("dev", (i - n_test - n_val) % 5)
    out = [{"wav": r["wav"], "genre": r["genre"], "split": assign.get(r["wav"], ("none", ""))[0],
            "fold": assign.get(r["wav"], ("none", ""))[1]} for r in rows]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["wav", "genre", "split", "fold"])
        w.writeheader()
        w.writerows(out)
    print(f"wrote {OUT}")
    print("split counts:", dict(Counter(r["split"] for r in out)))
    print("dev folds:   ", dict(sorted(Counter(r["fold"] for r in out if r["split"] == "dev").items())))
    print("per genre (dev/val/test):")
    for genre in sorted(by_genre):
        c = Counter(r["split"] for r in out if r["genre"] == genre)
        print(f"  {genre:10s} {c['dev']:3d} {c['val']:3d} {c['test']:3d}   (none {c['none']})")


if __name__ == "__main__":
    main()
