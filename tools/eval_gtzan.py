#!/usr/bin/env python3
"""Score the key estimator offline on the GTZAN corpus (no speaker, no microphone).

Runs the Python port of the watch pipeline (tools/musikey_ref.py) on each clip and compares the
consensus key with the manifest labels (test_music/gtzan/manifest.csv, built from Lerch's labels
and cross-checked against VISAL's relative-major labels).

Run from the repository root, with the conda env active:

    tools/eval_gtzan.py                          # all labeled tracks, first 20 s of each (what the app hears)
    tools/eval_gtzan.py --genre classical        # one genre
    tools/eval_gtzan.py --offset 5 --seconds 20  # a different window
    tools/eval_gtzan.py --limit 50               # quick smoke test
    tools/eval_gtzan.py --out tools/data/gtzan_eval.csv   # per-track results

Caveats: GTZAN clips are 30 s, 22.05 kHz, mono, and their key labels are noisy (the two label sources
disagree on some tracks), so treat the numbers as a relative yardstick, not absolute truth.
The "agreed" subset uses only tracks where both label sources give the same relative-major key.
"""
import argparse
import csv
import sys
import wave
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import musikey_ref as m  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
GTZAN = REPO / "test_music" / "gtzan"
PC = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
MIREX = {"exact": 1.0, "fifth": 0.5, "relative": 0.3, "parallel": 0.2, "other": 0.0}


def relation(found, ref):
    (ft, fm), (rt, rm) = found, ref
    if found == ref:
        return "exact"
    if fm == rm and (ft - rt) % 12 in (7, 5):
        return "fifth"
    if fm == "major" and rm == "minor" and ft == (rt + 3) % 12:
        return "relative"
    if fm == "minor" and rm == "major" and ft == (rt - 3) % 12:
        return "relative"
    if ft == rt and fm != rm:
        return "parallel"
    return "other"


def load_wav(path, offset, seconds):
    with wave.open(str(path)) as w:
        sr, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        w.setpos(min(int(offset * sr), w.getnframes()))
        raw = w.readframes(int(seconds * sr))
    if width != 2:
        raise ValueError(f"{path}: expected 16-bit PCM")
    x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return x, sr


def run_one(args):
    row, offset, seconds = args
    x, sr = load_wav(GTZAN / row["wav"], offset, seconds)
    m.SR = float(sr)
    m.FRAME = 16384 if sr >= 32000 else 8192     # same rule as ChromaAnalyzer
    sums, frames = m.histogram3(x)
    if frames < 3:
        return row, None
    e = m.estimate_app(sums[0], tuple(sums))
    r, tonic, mode, name = e["ranked"][0]
    return row, {"found": (tonic, mode), "name": name, "r": r, "agree": e["agreement"],
                 "confident": e["confident"], "frames": frames,
                 "per_set": {k: v[2] for k, v in e["per_set"].items()}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--genre")
    ap.add_argument("--offset", type=float, default=0.0, help="seconds into the clip to start (default 0)")
    ap.add_argument("--seconds", type=float, default=20.0, help="seconds to analyze (default 20, as in the app)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N rows (after genre filter)")
    ap.add_argument("--out", help="write per-track results to this CSV")
    a = ap.parse_args()

    rows = list(csv.DictReader(open(GTZAN / "manifest.csv", encoding="utf-8")))
    if a.genre:
        rows = [r for r in rows if r["genre"] == a.genre]
    if a.limit:
        rows = rows[:a.limit]
    scored = rows                                  # every track has a VISAL relative-major label
    n_def = sum(1 for r in rows if r["key"])
    print(f"{len(rows)} tracks selected, {n_def} with a definite major/minor label from Lerch "
          f"(all of classical lacks one); window {a.offset:g}-{a.offset + a.seconds:g} s")

    with Pool() as pool:
        results = pool.map(run_one, [(r, a.offset, a.seconds) for r in scored], chunksize=8)

    stats = defaultdict(lambda: defaultdict(list))   # group -> metric -> values
    rel_counts = Counter()
    out = []
    for row, res in results:
        if res is None:
            continue
        # "pair" metric (works for every track, classical included): does the found key's
        # relative-major pitch class equal VISAL's label? That ignores major vs minor.
        ft, fm = res["found"]
        found_rm = ft if fm == "major" else (ft + 3) % 12
        pair_hit = found_rm == int(row["visal_relmajor_pc"])
        for g in ("ALL", row["genre"]):
            stats[g]["pair"].append(pair_hit)
            stats[g]["pn"].append(1)
        if not row["key"]:
            out.append({"wav": row["wav"], "genre": row["genre"], "reference": "(relative major only)",
                        "labels_agree": "", "found": res["name"], "relation": "pair-hit" if pair_hit else "pair-miss",
                        "r": f"{res['r']:.3f}", "votes": res["agree"], "confident": int(res["confident"])})
            continue
        ref = (PC[row["tonic"]], row["mode"])
        rel = relation(res["found"], ref)
        w = MIREX[rel]
        both = row["agree"] == "1"
        for g in ("ALL", row["genre"]) + (("agreed labels",) if both else ()):
            s = stats[g]
            s["w"].append(w)
            s["exact"].append(rel == "exact")
            if res["confident"]:
                s["c_w"].append(w)
                s["c_exact"].append(rel == "exact")
            s["n"].append(1)
        # does any single profile set beat the consensus?
        for name, k in res["per_set"].items():
            stats["ALL"][f"set:{name}"].append(MIREX[relation(k, ref)])
        rel_counts[rel] += 1
        out.append({"wav": row["wav"], "genre": row["genre"], "reference": row["key"],
                    "labels_agree": row["agree"], "found": res["name"], "relation": rel,
                    "r": f"{res['r']:.3f}", "votes": res["agree"], "confident": int(res["confident"])})

    def line(g):
        s = stats[g]
        n = len(s["n"])
        c = len(s["c_w"])
        pair = f"   key-family (relative-major) hit {100 * np.mean(s['pair']):5.1f}% of {len(s['pn'])}" if s["pn"] else ""
        if n == 0:
            return f"{g:15s} no major/minor labels{pair}"
        return (f"{g:15s} n={n:4d}  exact {100 * np.mean(s['exact']):5.1f}%  MIREX {np.mean(s['w']):.3f}   "
                f"confident {c:4d} ({100 * c / n:4.1f}%)  exact when confident "
                f"{(100 * np.mean(s['c_exact'])) if c else float('nan'):5.1f}%  MIREX when confident "
                f"{np.mean(s['c_w']) if c else float('nan'):.3f}{pair}")

    print()
    for g in ["ALL", "agreed labels"] + sorted(k for k in stats if k not in ("ALL", "agreed labels")):
        if stats[g]["n"] or stats[g]["pn"]:
            print(line(g))
    print()
    print("relation of the consensus to the reference:",
          ", ".join(f"{k} {rel_counts[k]}" for k in MIREX))
    print("single profile sets, MIREX over all tracks:",
          ", ".join(f"{k[4:]} {np.mean(v):.3f}" for k, v in stats["ALL"].items() if k.startswith("set:")))
    print(f"app estimate (learned model), MIREX over all tracks: {np.mean(stats['ALL']['w']):.3f}")

    if a.out:
        with open(a.out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(out[0]))
            w.writeheader()
            w.writerows(out)
        print(f"per-track results: {a.out}")


if __name__ == "__main__":
    main()
