#!/usr/bin/env python3
"""Compare two per-track result CSVs (Python port vs the real Swift code) on the same GTZAN tracks.

    tools/compare_eval.py tools/data/gtzan_eval.csv tools/data/gtzan_swift.csv

Both files need the columns wav, found, r, votes, confident. Small r differences are expected (the
Swift code works in 32-bit floats, the port in 64-bit); different keys or votes are what matter.
"""
import csv
import sys


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = {r["wav"]: r for r in csv.DictReader(f)}
    for r in rows.values():                     # eval_fmak.py writes p where the others write r
        r.setdefault("r", r.get("p", "0"))
    return rows


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    a, b = load(sys.argv[1]), load(sys.argv[2])
    common = sorted(set(a) & set(b))
    if not common:
        sys.exit("No tracks in common.")
    same_key = [w for w in common if a[w]["found"] == b[w]["found"]]
    same_votes = [w for w in common if a[w]["votes"] == b[w]["votes"]]
    same_conf = [w for w in common if a[w]["confident"] == b[w]["confident"]]
    dr = [abs(float(a[w]["r"]) - float(b[w]["r"])) for w in common]
    print(f"{len(common)} tracks in common ({len(a) - len(common)} only in the first file, "
          f"{len(b) - len(common)} only in the second)")
    print(f"same key:        {len(same_key)}  ({100 * len(same_key) / len(common):.1f}%)")
    print(f"same votes:      {len(same_votes)}")
    print(f"same confident:  {len(same_conf)}")
    print(f"max |r diff|:    {max(dr):.4f}   mean {sum(dr) / len(dr):.5f}")
    diff = [w for w in common if a[w]["found"] != b[w]["found"]]
    for w in diff[:15]:
        print(f"  differs: {w}  {a[w]['found']} (r {a[w]['r']}) vs {b[w]['found']} (r {b[w]['r']})")
    if len(diff) > 15:
        print(f"  ... and {len(diff) - 15} more")


if __name__ == "__main__":
    main()
