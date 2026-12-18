#!/usr/bin/env python3
"""Make the FMAK train/validation/test split, grouped by ARTIST (so one artist never straddles splits).

Artists tend to reuse keys, so a random track-level split would leak and flatter the scores.
Fixed seed; writes tools/data/fmak_splits.csv (fma_id, artist_id, split). Run once; the file is the record.

    python tools/fmak_splits.py
"""
import csv
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parent.parent
FMAK = REPO / "test_music" / "fmak"
OUT = REPO / "tools" / "data" / "fmak_splits.csv"
SEED = 20261217
FRACS = (("train", 0.6), ("val", 0.2), ("test", 0.2))


def main():
    if OUT.exists():
        sys.exit(f"{OUT} exists; the split is fixed once made. Delete it deliberately to remake it.")
    cache = FMAK / "_cache" / "fma_tracks_main.csv"
    with open(cache, newline="", encoding="utf-8") as f:
        rd = csv.reader(f)
        h0, h1 = next(rd), next(rd)
    top, cur = [], ""
    for x in h0:
        cur = x or cur
        top.append(cur)
    ai = next(i for i, (a, b) in enumerate(zip(top, h1)) if (a, b) == ("artist", "id"))
    df = pd.read_csv(cache, header=None, skiprows=3, usecols=[0, ai], names=["id", "artist"], low_memory=False)
    artist = {int(r.id): (int(r.artist) if r.artist == r.artist else -int(r.id)) for r in df.itertuples()}

    rows = list(csv.DictReader(open(FMAK / "manifest.csv", encoding="utf-8")))
    ids = [int(r["fma_id"]) for r in rows]
    arts = sorted({artist[i] for i in ids})
    rng = np.random.default_rng(SEED)
    rng.shuffle(arts)
    n = len(arts)
    cut1, cut2 = int(FRACS[0][1] * n), int((FRACS[0][1] + FRACS[1][1]) * n)
    which = {}
    for k, a in enumerate(arts):
        which[a] = "train" if k < cut1 else "val" if k < cut2 else "test"
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["fma_id", "artist_id", "split"])
        for i in ids:
            w.writerow([i, artist[i], which[artist[i]]])
    cnt = Counter(which[artist[i]] for i in ids)
    print(f"{n} artists, {len(ids)} tracks: {dict(cnt)}")
    big = Counter(artist[i] for i in ids).most_common(3)
    print("largest artists (tracks):", big)


if __name__ == "__main__":
    main()
