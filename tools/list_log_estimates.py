#!/usr/bin/env python3
"""List the final estimate of listening sessions that have no reference key.

Use it for sessions recorded "in the wild" (a concert, a car radio) where nobody can score them yet.
Run from the repository root with the conda env active:

    python tools/list_log_estimates.py --from 20261220-190000 --to 20261220-235959 \
        --csv docs/test_results/data/concert_2026-12-20_estimates.csv

Options:
  --dir   folder with musikey-YYYYMMDD-HHMMSS.tsv logs (default tools/data/watch_logs)
  --from / --to   first and last log time, YYYYMMDD-HHMMSS, inclusive (default: all logs)
  --csv   also write the table to this file

One row per log: when the session started (the watch's clock), how many estimates it holds, how many seconds it ran,
the winning key with its probability and its lead over the runner-up, the runner-up, the symbolic-profile votes,
and whether the app would have shown it as "confident" (probability >= 0.4).
A session that ran well under 20 s was cut short (screen off, app left).
"""
import argparse
import csv
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import evaluate_logs as ev   # noqa: E402
import musikey_ref as m      # noqa: E402

COLS = ["log_file", "started", "estimates", "seconds", "found", "p", "lead", "runner_up", "votes", "confident"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=str(REPO / "tools" / "data" / "watch_logs"))
    ap.add_argument("--from", dest="first", default="00000000-000000")
    ap.add_argument("--to", dest="last", default="99999999-999999")
    ap.add_argument("--csv")
    a = ap.parse_args()

    rows = []
    for p in sorted(Path(a.dir).glob("musikey-*.tsv")):
        stamp = p.stem.split("musikey-")[1]
        if not (a.first <= stamp <= a.last):
            continue
        d = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]} {stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}"
        reports = ev.read_log(p)
        if not reports:
            rows.append([p.name, d, 0, 0, "", "", "", "", "", ""])
            continue
        e = m.estimate_app(reports[-1][1], ev.read_log3(p)[-1])
        (p1, _, _, f1), (p2, _, _, f2) = e["ranked"][0], e["ranked"][1]
        rows.append([p.name, d, len(reports), f"{reports[-1][0]:.0f}", f1, f"{p1:.2f}", f"{p1 - p2:.2f}", f2,
                     e["agreement"], int(e["confident"])])

    print("\t".join(COLS))
    for r in rows:
        print("\t".join(str(x) for x in r))
    if a.csv:
        Path(a.csv).parent.mkdir(parents=True, exist_ok=True)
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(COLS)
            w.writerows(rows)
        print(f"wrote {a.csv}", file=sys.stderr)


if __name__ == "__main__":
    main()
