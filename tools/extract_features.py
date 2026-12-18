#!/usr/bin/env python3
"""One audio pass -> cached per-segment chroma features for several front ends (GTZAN gold + FMAK).

For the first 20 s of each track (22.05 kHz, 8192-sample frames, hop 4096, frames with RMS < 0.002 skipped) it stores, for
FOUR 5-second segments, the sum of per-frame sum-to-1 chroma vectors, for these front ends:
  v0    the app's front end (FFT bins 100-800 Hz, |X|^1.5, nearest semitone)
  cqt   constant-Q transform, one centred bin per semitone G2..F#5 (43..78), Q = 16.8, |X|^1.5
  harm  v0 plus sub-harmonic credit: energy at f also votes (weights 1, .5, .33) for the pitch class of f/2 and f/3
        (bins 100-2400 Hz, fundamentals kept to 100-800 Hz)
  peak  v0 restricted to local spectral maxima

Resumable (shards of 300 tracks in tools/data/features_shards/); each call works for at most --budget seconds.

    python tools/extract_features.py --budget 150      # repeat until it says "all shards done"
    python tools/extract_features.py --merge           # -> tools/data/features.npz
"""
import argparse
import csv
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import sweep_cv as sc           # noqa: E402

REPO = Path(__file__).resolve().parent.parent
FMAK = REPO / "test_music" / "fmak"
DATA = REPO / "tools" / "data"
SHARDS = DATA / "features_shards"
SR, FRAME, HOP, SEG_S, N_SEG = 22050, 8192, 4096, 5.0, 4
MIN_HZ, MAX_HZ, MIN_RMS, EXPO = 100.0, 800.0, 0.002, 1.5
VARIANTS = ("v0", "cqt", "harm", "peak")
Q = 16.8
NOTES = np.arange(43, 79)                                   # G2 .. F#5


def build_tables():
    k = np.arange(1, FRAME // 2)
    freq = k * SR / FRAME
    t = {}
    band = (freq >= MIN_HZ) & (freq <= MAX_HZ)
    t["bins"] = k[band]
    t["pc"] = np.mod(np.rint(69 + 12 * np.log2(freq[band] / 440)).astype(int), 12)
    # harmonic credit
    hb, hp, hw = [], [], []
    for kh, w in ((1, 1.0), (2, 0.5), (3, 1 / 3)):
        f0 = freq / kh
        sel = (f0 >= MIN_HZ) & (f0 <= MAX_HZ) & (freq <= 2400)
        hb.append(k[sel]); hp.append(np.mod(np.rint(69 + 12 * np.log2(f0[sel] / 440)).astype(int), 12)); hw.append(np.full(sel.sum(), w))
    t["h_bins"], t["h_pc"], t["h_w"] = np.concatenate(hb), np.concatenate(hp), np.concatenate(hw)
    # constant-Q kernels, centred in the middle of an 8192-sample frame
    Ns = [int(round(Q * SR / (440 * 2 ** ((m - 69) / 12)))) for m in NOTES]
    L = max(Ns) | 1
    Kc, Ks = np.zeros((L, len(NOTES))), np.zeros((L, len(NOTES)))
    for j, (m, N) in enumerate(zip(NOTES, Ns)):
        f = 440 * 2 ** ((m - 69) / 12)
        n = np.arange(N) - N // 2
        win = 0.5 + 0.5 * np.cos(2 * np.pi * n / N)           # Hann, centred
        lo = L // 2 + n[0]
        Kc[lo:lo + N, j] = win * np.cos(2 * np.pi * f * n / SR) / N
        Ks[lo:lo + N, j] = win * np.sin(2 * np.pi * f * n / SR) / N
    t["Kc"], t["Ks"], t["L"] = Kc, Ks, L
    t["window"] = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(FRAME) / FRAME)
    t["note_pc"] = np.mod(NOTES, 12)
    return t


T = None


def features(item):
    global T
    if T is None:
        T = build_tables()
    path = (g.GTZAN if item["dataset"] == 0 else FMAK) / item["wav"]
    x, sr = g.load_wav(path, 0.0, 20.0)
    assert int(sr) == SR, (path, sr)
    seg = np.zeros((len(VARIANTS), N_SEG, 12))
    cnt = np.zeros(N_SEG)
    L = T["L"]
    xp = np.pad(x, (L, L))
    starts = [s for s in range(0, len(x) - FRAME + 1, HOP) if np.sqrt(np.mean(x[s:s + FRAME] ** 2)) >= MIN_RMS]
    if not starts:
        return item, None, None
    frames_c = np.stack([xp[L + s + FRAME // 2 - L // 2: L + s + FRAME // 2 - L // 2 + L] for s in starts])
    cq = np.sqrt((frames_c @ T["Kc"]) ** 2 + (frames_c @ T["Ks"]) ** 2) ** EXPO         # (frames, 36)
    for i, s in enumerate(starts):
        sg = min(N_SEG - 1, int(s / (SEG_S * SR)))
        mag = np.abs(np.fft.rfft(x[s:s + FRAME] * T["window"]))[1:FRAME // 2]
        p = mag ** EXPO
        v0 = np.bincount(T["pc"], weights=p[T["bins"] - 1], minlength=12)
        cqc = np.bincount(T["note_pc"], weights=cq[i], minlength=12)
        hm = np.bincount(T["h_pc"], weights=p[T["h_bins"] - 1] * T["h_w"], minlength=12)
        m_in = mag[T["bins"] - 1]
        left = mag[T["bins"] - 2] if T["bins"][0] > 1 else m_in
        right = mag[T["bins"]]
        peaks = (m_in > left) & (m_in >= right)
        pk = np.bincount(T["pc"], weights=np.where(peaks, m_in ** EXPO, 0.0), minlength=12)
        ok = True
        for vi, c in enumerate((v0, cqc, hm, pk)):
            s_ = c.sum()
            if s_ > 0:
                seg[vi, sg] += c / s_
            else:
                ok = False
        cnt[sg] += 1
    return item, seg, cnt


def items():
    out = []
    split = {r["wav"]: r["split"] for r in csv.DictReader(open(sc.SPLITS, encoding="utf-8"))}
    for r in csv.DictReader(open(g.GTZAN / "manifest.csv", encoding="utf-8")):
        if r["key"]:
            out.append({"dataset": 0, "wav": r["wav"], "id": r["wav"], "tonic": g.PC[r["tonic"]], "mode": r["mode"],
                        "split": split[r["wav"]], "group": r["wav"]})
    fs = {int(r["fma_id"]): r for r in csv.DictReader(open(DATA / "fmak_splits.csv", encoding="utf-8"))}
    for r in csv.DictReader(open(FMAK / "manifest.csv", encoding="utf-8")):
        s = fs[int(r["fma_id"])]
        out.append({"dataset": 1, "wav": r["wav"], "id": r["fma_id"], "tonic": g.PC[r["tonic"]], "mode": r["mode"],
                    "split": s["split"], "group": "a" + s["artist_id"]})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--budget", type=float, default=150.0)
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--shard", type=int, default=300)
    ap.add_argument("--limit", type=int, default=0, help="smoke test: first N items, nothing saved")
    a = ap.parse_args()
    its = items()
    if a.limit:
        t0 = time.time()
        with Pool() as pool:
            res = pool.map(features, its[:a.limit] + its[-a.limit:], chunksize=4)
        print(f"{len(res)} tracks in {time.time() - t0:.1f}s")
        z = np.load(DATA / "fmak_hist.npz")
        idx = {int(i): k for k, i in enumerate(z["fma_id"])}
        errs = []
        for item, seg, cnt in res:
            if item["dataset"] == 1 and seg is not None and int(item["id"]) in idx:
                h = seg[0].sum(axis=0)
                h /= h.sum()
                ref = z["hist"][idx[int(item["id"])]]
                ref = ref / ref.sum()
                errs.append(np.abs(h - ref).max())
        print("v0 vs cached fmak_hist (max abs diff over tracks):", max(errs) if errs else "n/a")
        item, seg, cnt = res[-1]
        for vi, v in enumerate(VARIANTS):
            h = seg[vi].sum(axis=0)
            print(v, np.round(h / h.sum(), 3))
        return
    SHARDS.mkdir(parents=True, exist_ok=True)
    n_sh = (len(its) + a.shard - 1) // a.shard
    if a.merge:
        parts = [np.load(SHARDS / f"shard_{i:03d}.npz") for i in range(n_sh)]
        keep = np.concatenate([p["ok"] for p in parts])
        cat = lambda k: np.concatenate([p[k] for p in parts])[keep]             # noqa: E731
        np.savez_compressed(DATA / "features.npz", seg=cat("seg"), cnt=cat("cnt"), dataset=cat("dataset"), id=cat("id"),
                            tonic=cat("tonic"), mode=cat("mode"), split=cat("split"), group=cat("group"),
                            variants=np.array(VARIANTS))
        print(f"merged {keep.sum()} tracks -> {DATA / 'features.npz'}")
        return
    t0 = time.time()
    done = 0
    for i in range(n_sh):
        f = SHARDS / f"shard_{i:03d}.npz"
        if f.exists():
            done += 1
            continue
        if time.time() - t0 > a.budget:
            break
        part = its[i * a.shard:(i + 1) * a.shard]
        with Pool() as pool:
            res = pool.map(features, part, chunksize=4)
        ok = np.array([s is not None for _, s, _ in res])
        z4 = np.zeros((len(VARIANTS), N_SEG, 12))
        np.savez_compressed(
            f, ok=ok, seg=np.stack([s if s is not None else z4 for _, s, _ in res]),
            cnt=np.stack([c if c is not None else np.zeros(N_SEG) for _, _, c in res]),
            dataset=np.array([it["dataset"] for it in part]), id=np.array([it["id"] for it in part]),
            tonic=np.array([it["tonic"] for it in part]), mode=np.array([it["mode"] for it in part]),
            split=np.array([it["split"] for it in part]), group=np.array([it["group"] for it in part]))
        done += 1
        print(f"shard {i + 1}/{n_sh} done ({time.time() - t0:.0f}s)", flush=True)
    print("all shards done" if done == n_sh else f"{done}/{n_sh} shards done; run again")


if __name__ == "__main__":
    main()
