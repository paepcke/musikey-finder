"""Sanity-check the musikey pipeline on synthetic chord progressions.

Runs the NumPy reference implementation (musikey_ref.py, a port of the Swift code) on
synthesized audio and checks the consensus key. Run from the repository root, with the
conda env active:

    python tools/check_key_pipeline.py

Exit status is 0 if every synthetic test case is detected correctly, else 1.
"""
import sys

import musikey_ref as m

C_MAJOR = [[48, 60, 64, 67], [53, 65, 69, 72], [55, 67, 71, 74], [48, 60, 64, 67]]   # C F G C
A_MINOR = [[45, 57, 60, 64], [50, 62, 65, 69], [52, 64, 68, 71], [45, 57, 60, 64]]   # Am Dm E Am

CASES = [  # (label, progression, transpose, expected tonic, expected mode)
    ("C major", C_MAJOR, 0, 0, "major"),
    ("C major +3 (E♭ major)", C_MAJOR, 3, 3, "major"),
    ("A minor", A_MINOR, 0, 9, "minor"),
    ("A minor +2 (B minor)", A_MINOR, 2, 11, "minor"),
]


def main():
    failures = 0
    for label, prog, transpose, tonic, mode in CASES:
        sums, frames = m.histogram3(m.synthesize(prog, transpose=transpose))
        e = m.estimate_app(sums[0], tuple(sums))
        best, runner = e["ranked"][0], e["ranked"][1]
        ok = (best[1], best[2]) == (tonic, mode)
        failures += not ok
        votes = " ".join(f"{n[:2]}={v[1]}" for n, v in e["per_set"].items())
        print(f"{'PASS' if ok else 'FAIL'}  {label:24s} frames={frames}  best={best[3]} p={best[0]:.3f}  "
              f"next={runner[3]} p={runner[0]:.3f}  votes {e['agreement']}/{e['n_sets']} "
              f"{'confident' if e['confident'] else 'UNSURE'}  [{votes}]")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
