#!/usr/bin/env python3
"""Re-score logged listening sessions against the songs' reference keys.

Reads tools/data/sessions.csv (one row per song/session) and the musikey-*.tsv logs it points
to. For each log it recomputes the consensus key from the logged histogram, at the end of the
session, and compares it with the reference key. Rows without a log file are listed but skipped.

Run from the repository root, with the conda env active:

    tools/evaluate_logs.py            # final estimate per session
    tools/evaluate_logs.py --timeline # also show the estimate every 2 seconds

The match categories and weights follow the MIREX key-detection evaluation:
exact 1.0, perfect fifth 0.5, relative major/minor 0.3, parallel major/minor 0.2, other 0.
"""
import argparse
import csv
import re
import sys
from pathlib import Path

import numpy as np

import musikey_ref as m

DATA = Path(__file__).resolve().parent / "data"
PC_LABELS = ["C", "Cs", "D", "Ds", "E", "F", "Fs", "G", "Gs", "A", "As", "B"]
SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
WEIGHTS = {"exact": 1.0, "fifth": 0.5, "relative": 0.3, "parallel": 0.2, "other": 0.0}


def parse_key(text):
    """'D♭ major', 'Db major', 'f# minor' -> (tonic pitch class, mode)."""
    match = re.match(r"^\s*([A-Ga-g])\s*([♭♯#b]?)\s*(major|minor)\s*$", text.replace("♭", "b").replace("♯", "#"))
    if not match:
        return None
    letter, accidental, mode = match.groups()
    tonic = SEMITONES[letter.upper()] + {"": 0, "#": 1, "b": -1}[accidental]
    return tonic % 12, mode


def relation(found, ref):
    (t, mode), (rt, rmode) = found, ref
    if found == ref:
        return "exact"
    if mode == rmode and (t - rt) % 12 in (5, 7):
        return "fifth"
    if rmode == "major" and mode == "minor" and t == (rt + 9) % 12:
        return "relative"
    if rmode == "minor" and mode == "major" and t == (rt + 3) % 12:
        return "relative"
    if t == rt and mode != rmode:
        return "parallel"
    return "other"


def read_log(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if not r["t_sec"].startswith("#")]
    return [(float(r["t_sec"]), np.array([float(r["h_" + c]) for c in PC_LABELS])) for r in rows]


def read_log3(path):
    """Per report: (app, harmonic, peak) histograms; logs from before 2026-12-19 only have the app histogram, which then stands in."""
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if not r["t_sec"].startswith("#")]
    out = []
    for r in rows:
        app = np.array([float(r["h_" + c]) for c in PC_LABELS])
        if "hh_C" in r:
            out.append((app, np.array([float(r["hh_" + c]) for c in PC_LABELS]), np.array([float(r["hp_" + c]) for c in PC_LABELS])))
        else:
            out.append((app, app, app))
    return out


def describe(e):
    top = e["ranked"][0]
    votes = " ".join(f"{n[:2]}={v[1]}" for n, v in e["per_set"].items())
    return (f"{top[3]:10s} p={top[0]:.2f}  votes {e['agreement']}/{e['n_sets']} "
            f"{'confident' if e['confident'] else 'UNSURE   '}  [{votes}]")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--timeline", action="store_true", help="also print the estimate every 2 seconds")
    args = parser.parse_args()

    with open(DATA / "sessions.csv", newline="", encoding="utf-8") as f:
        sessions = list(csv.DictReader(f))

    scored, total = 0, 0.0
    for s in sessions:
        ref = parse_key(s["reference_key"])
        status = s["reference_status"]
        if not s["log_file"]:
            print(f"-- no log yet: {s['title']} (reference {s['reference_key']}, {status})")
            continue
        series = read_log(DATA / s["log_file"])
        series3 = read_log3(DATA / s["log_file"])
        e = m.estimate_app(series[-1][1], series3[-1])
        top = e["ranked"][0]
        found = (top[1], top[2])
        rel = relation(found, ref) if ref else "n/a"
        print(f"\n{s['title']}   [{s['log_file']}]")
        print(f"  reference: {s['reference_key']} ({status}, {s['reference_source']})")
        print(f"  final:     {describe(e)}")
        print(f"  match:     {rel}")
        if ref:
            ranks = [(r[1], r[2]) for r in e["ranked"]]
            hits = [(t, m.estimate_app(h, h3)) for (t, h), h3 in zip(series, series3)]
            right = [x for _, x in hits if (x["ranked"][0][1], x["ranked"][0][2]) == ref]
            sure = [x for _, x in hits if x["confident"]]
            sure_right = [x for x in sure if (x["ranked"][0][1], x["ranked"][0][2]) == ref]
            print(f"  reference ranks #{ranks.index(ref) + 1} of 24 in the final consensus; "
                  f"consensus equalled the reference in {len(right)}/{len(hits)} estimates; "
                  f"confident and right in {len(sure_right)}/{len(sure)} confident estimates")
        if args.timeline:
            for (t, h), h3 in zip(series, series3):
                if t % 2 == 0:
                    print(f"    t={t:4.0f}  {describe(m.estimate_app(h, h3))}")
        if status == "user-stated" and ref:
            scored += 1
            total += WEIGHTS[rel]
    if scored:
        print(f"\nMIREX-weighted score on user-stated references: {total:.1f} / {scored}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
