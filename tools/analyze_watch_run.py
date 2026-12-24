#!/usr/bin/env python3
"""Summarize an unattended watch run (tools/data/watch_results.csv, written by tools/watch_batch.py).

Run from the repository root with the conda env active:

    python tools/analyze_watch_run.py

Writes docs/test_results/data/watch_overnight_by_genre.csv and prints the tables used in
docs/test_results/T4-watch-overnight-2026-12-23.md as Markdown.

Conventions (same as the web page, tools/build_web.py):
  * Every clip that was played counts. A clip for which the watch produced no estimate is an
    outcome "none" (the user would have seen nothing) and scores 0.
  * "offline" = the same clip analysed from the clean file (first 20 s), taken from the evaluation CSVs.
  * Exact-column intervals are 95% Wilson intervals.
"""
import csv
import math
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RESULTS = REPO / "tools" / "data" / "watch_results.csv"
OUT = REPO / "docs" / "test_results" / "data" / "watch_overnight_by_genre.csv"
MIREX = {"exact": 1.0, "fifth": 0.5, "relative": 0.3, "parallel": 0.2, "other": 0.0, "none": 0.0}
FEW = 20


def wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def live_rel(r):
    return r["live_relation"] if r["live_status"] == "ok" else "none"


def summarize(rows):
    n = len(rows)
    c = Counter(live_rel(r) for r in rows)
    o = Counter(r["offline_relation"] for r in rows)
    ok = [r for r in rows if r["live_status"] == "ok"]
    conf = [r for r in ok if r["live_confident"] == "1"]
    lo, hi = wilson(c["exact"], n)
    return {
        "n": n, **{f"live_{k}": c[k] for k in MIREX}, "live_confident": len(conf),
        "live_exact_when_confident": sum(r["live_relation"] == "exact" for r in conf),
        "live_same_notes": c["exact"] + c["relative"], "live_same_tonic": c["exact"] + c["parallel"],
        "live_fifth_neighbor": c["exact"] + c["fifth"],
        "live_exact_lo": lo, "live_exact_hi": hi,
        "live_mirex": sum(MIREX[k] * c[k] for k in MIREX) / n,
        "file_exact": o["exact"], "file_mirex": sum(MIREX[k] * o[k] for k in MIREX) / n,
        "file_confident": sum(r["offline_confident"] == "1" for r in rows),
        "file_exact_when_confident": sum(r["offline_confident"] == "1" and r["offline_relation"] == "exact" for r in rows),
    }


def pct(k, n):
    return "-" if n == 0 else f"{100 * k / n:.0f}%"


def main():
    rows = list(csv.DictReader(open(RESULTS, newline="", encoding="utf-8")))
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(r)
    table = {"all genres": summarize(rows)}
    for g, v in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        table[g] = summarize(v)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    cols = ["genre"] + list(table["all genres"])
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for g, t in table.items():
            w.writerow([g] + [f"{t[k]:.4f}" if isinstance(t[k], float) else t[k] for k in cols[1:]])

    t = table["all genres"]
    n = t["n"]
    print(f"clips played {n}; with an estimate {n - t['live_none']}; no estimate {t['live_none']}")
    print(f"live  exact {pct(t['live_exact'], n)}  MIREX {t['live_mirex']:.3f}  (no-estimate clips scored 0)")
    ok = [r for r in rows if r["live_status"] == "ok"]
    mi_ok = sum(MIREX[r["live_relation"]] for r in ok) / len(ok)
    mf_ok = sum(MIREX[r["offline_relation"]] for r in ok) / len(ok)
    print(f"live  exact {pct(sum(r['live_relation'] == 'exact' for r in ok), len(ok))}  MIREX {mi_ok:.3f}  (only the {len(ok)} clips with an estimate)")
    print(f"file  exact {pct(t['file_exact'], n)}  MIREX {t['file_mirex']:.3f}  (same {n} clips)")
    print(f"file  exact {pct(sum(r['offline_relation'] == 'exact' for r in ok), len(ok))}  MIREX {mf_ok:.3f}  (same {len(ok)} clips with a watch estimate)")

    # paired difference over all clips, no-estimate scored 0
    d = [MIREX[live_rel(r)] - MIREX[r["offline_relation"]] for r in rows]
    mean = sum(d) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in d) / (n - 1))
    print(f"paired MIREX difference live - file {mean:+.3f}  (z {mean / (sd / math.sqrt(n)):.1f}, n {n})")
    both = sum(r["live_relation"] == "exact" and r["offline_relation"] == "exact" for r in ok)
    live_only = sum(r["live_relation"] == "exact" and r["offline_relation"] != "exact" for r in ok)
    file_only = sum(r["live_relation"] != "exact" and r["offline_relation"] == "exact" for r in ok)
    neither = len(ok) - both - live_only - file_only
    chi = (abs(live_only - file_only) - 1) ** 2 / (live_only + file_only)
    print(f"exact, clips with an estimate: both {both}, watch only {live_only}, file only {file_only}, neither {neither}; McNemar chi2 {chi:.1f}")
    print(f"same key on watch and file: {sum(r['live_found'] == r['offline_found'] for r in ok)} of {len(ok)}")

    print("\n| Genre | Clips | No answer | Exact (95% interval) | Fifth | Relative | Parallel | Other | Same notes | Same tonic | Fifth neighbor | Sure | Right when sure | Score | File exact | File score |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for g, s in table.items():
        k = s["n"]
        flag = " (few)" if k < FEW else ""
        print(f"| {g}{flag} | {k} | {pct(s['live_none'], k)} | {pct(s['live_exact'], k)} ({100 * s['live_exact_lo']:.0f}-{100 * s['live_exact_hi']:.0f}) "
              f"| {pct(s['live_fifth'], k)} | {pct(s['live_relative'], k)} | {pct(s['live_parallel'], k)} | {pct(s['live_other'], k)} "
              f"| {pct(s['live_same_notes'], k)} | {pct(s['live_same_tonic'], k)} | {pct(s['live_fifth_neighbor'], k)} "
              f"| {pct(s['live_confident'], k)} | {pct(s['live_exact_when_confident'], s['live_confident'])} | {s['live_mirex']:.2f} "
              f"| {pct(s['file_exact'], k)} | {s['file_mirex']:.2f} |")

    print("\nBy position in the run (thirds):")
    third = n // 3
    for i in range(3):
        seg = rows[i * third:(i + 1) * third if i < 2 else n]
        s = summarize(seg)
        print(f"  clips {i * third + 1}-{i * third + len(seg)}: watch exact {pct(s['live_exact'], s['n'])}, file exact {pct(s['file_exact'], s['n'])}, "
              f"no answer {s['live_none']}")

    print("\nClips with no estimate (every frame under the loudness gate):")
    for r in rows:
        if r["live_status"] != "ok":
            print(f"  #{r['order']} {r['group']} {r['wav'].split('/')[-1]}  file analysis: {r['offline_found']} p={r['offline_p']}")


if __name__ == "__main__":
    main()
