#!/usr/bin/env python3
"""Randomized live (speaker -> microphone -> watch simulator) tests drawn from GTZAN.

Workflow, run from the repository root with the conda env active:

    tools/gtzan_live.py draw --n 10            # pick 10 random tracks (genre-balanced, never repeated)
                                               # and print the afplay command for each, in order
    ...play track 1, tap Listen in the simulator, wait for the 20 s run to finish; then track 2, etc...
    tools/gtzan_live.py collect                # pair the new simulator logs with the draws (in order),
                                               # score them, and append the results to tools/data/gtzan_live.csv
    tools/gtzan_live.py status                 # what is drawn, pending, and done
    tools/gtzan_live.py skip 4                 # drop pending draw #4 (e.g. you could not play it)

Each result row records genre, file, reference key, the key the simulator run found, and, for comparison,
what the offline pipeline finds on the clean WAV, so the cost of the speaker/microphone path is visible.

The answer key is stored in the files but never printed by `draw`, so the test stays blind.
Pairing is by order: the n-th new log after the draw belongs to the n-th pending draw. If you had a
bad run, `collect --dry-run` shows the pairing; fix it with `--map musikey-YYYYMMDD-HHMMSS.tsv=ORDER`,
or ignore a log with `--ignore musikey-YYYYMMDD-HHMMSS.tsv`.
Set MUSIKEY_DATA_DIR to keep the state files somewhere other than tools/data (used for testing).
"""
import argparse
import csv
import datetime as dt
import glob
import os
import random
import shutil
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import evaluate_logs as ev      # noqa: E402
import musikey_ref as m         # noqa: E402

DATA = Path(os.environ.get("MUSIKEY_DATA_DIR") or g.REPO / "tools" / "data")
QUEUE = DATA / "gtzan_live_queue.csv"
LIVE = DATA / "gtzan_live.csv"
QCOLS = ["order", "wav", "genre", "reference", "drawn_at", "seed", "baseline_log"]
LCOLS = ["order", "wav", "genre", "reference", "log_file",
         "live_found", "live_relation", "live_pair_hit", "live_r", "live_votes", "live_confident",
         "offline_found", "offline_relation", "offline_pair_hit", "offline_r", "offline_votes",
         "offline_confident", "collected_at"]
LOG_DIR_GLOB = "Library/Developer/CoreSimulator/Devices/*/data/Containers/Data/Application/*/Documents"


def read_csv(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, cols, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def manifest():
    return read_csv(g.GTZAN / "manifest.csv")


def reference_text(row):
    return row["key"] or f"{m.MAJOR_NAMES[int(row['visal_relmajor_pc'])]} major or its relative minor"


def find_log_dir(explicit):
    if explicit:
        return Path(explicit).expanduser()
    best = None
    for d in glob.glob(str(Path.home() / LOG_DIR_GLOB)):
        logs = sorted(Path(d).glob("musikey-*.tsv"))
        if logs and (best is None or logs[-1].name > best[1]):
            best = (Path(d), logs[-1].name)
    if best is None:
        sys.exit("Could not find the simulator log folder; pass --logs DIR.")
    return best[0]


def newest_log_name(logs_dir):
    logs = sorted(Path(logs_dir).glob("musikey-*.tsv"))
    return logs[-1].name if logs else ""


def score(row, found):
    """-> (relation, pair_hit). `found` is (tonic pitch class, mode)."""
    ft, fm = found
    pair_hit = (ft if fm == "major" else (ft + 3) % 12) == int(row["visal_relmajor_pc"])
    if row["key"]:
        return g.relation(found, (g.PC[row["tonic"]], row["mode"])), pair_hit
    return ("pair-hit" if pair_hit else "pair-miss"), pair_hit


def cmd_draw(a):
    live, queue = read_csv(LIVE), read_csv(QUEUE)
    taken = {r["wav"] for r in live + queue}
    wanted = set(a.genres.split(",")) if a.genres else None
    pool = defaultdict(list)
    for r in manifest():
        if r["wav"] in taken or (wanted and r["genre"] not in wanted):
            continue
        pool[r["genre"]].append(r)
    if not pool:
        sys.exit("Nothing left to draw.")
    seed = a.seed if a.seed is not None else random.SystemRandom().randrange(10 ** 6)
    rng = random.Random(seed)
    genres = sorted(pool)
    rng.shuffle(genres)
    for name in genres:
        rng.shuffle(pool[name])
    picked = []
    while len(picked) < a.n and any(pool.values()):
        for name in genres:
            if pool[name] and len(picked) < a.n:
                picked.append(pool[name].pop())
    try:
        baseline = newest_log_name(find_log_dir(a.logs))
    except SystemExit:
        baseline = ""
    order0 = max([int(r["order"]) for r in live + queue] + [0]) + 1
    now = dt.datetime.now().isoformat(timespec="seconds")
    new = [{"order": order0 + i, "wav": r["wav"], "genre": r["genre"], "reference": reference_text(r),
            "drawn_at": now, "seed": seed, "baseline_log": baseline} for i, r in enumerate(picked)]
    write_csv(QUEUE, QCOLS, queue + new)
    print(f"Drew {len(new)} tracks (seed {seed}). Play each from the project root, then tap Listen:\n")
    stage = Path(a.stage) if a.stage else None
    if stage:
        stage.mkdir(parents=True, exist_ok=True)
    for r in new:
        if stage:
            shutil.copy(g.GTZAN / r["wav"], stage / f"{int(r['order']):03d}.wav")
            print(f"  #{r['order']:<3d} afplay -t 24 \"{stage / (format(int(r['order']), '03d') + '.wav')}\"")
        else:
            print(f"  #{r['order']:<3d} {r['genre']:10s} afplay -t 24 \"test_music/gtzan/{r['wav']}\"")
    print("\nWhen done: tools/gtzan_live.py collect")


def cmd_status(a):
    live, queue = read_csv(LIVE), read_csv(QUEUE)
    print(f"{len(live)} collected, {len(queue)} pending.")
    for r in queue:
        print(f"  pending #{r['order']:<3s} {r['genre']:10s} {r['wav']}")


def cmd_skip(a):
    queue = read_csv(QUEUE)
    keep = [r for r in queue if int(r["order"]) != a.order]
    if len(keep) == len(queue):
        sys.exit(f"No pending draw #{a.order}.")
    write_csv(QUEUE, QCOLS, keep)
    print(f"Dropped pending draw #{a.order}.")


def cmd_collect(a):
    queue, live = read_csv(QUEUE), read_csv(LIVE)
    if not queue:
        sys.exit("No pending draws.")
    logs_dir = find_log_dir(a.logs)
    used = {r["log_file"] for r in live} | set(a.ignore or [])
    baseline = min(r["baseline_log"] for r in queue)
    if a.after:
        baseline = a.after
    new_logs = [p for p in sorted(logs_dir.glob("musikey-*.tsv")) if p.name > baseline and p.name not in used]

    pairing = {}                                           # order -> log path
    for item in a.map or []:
        name, order = item.rsplit("=", 1)
        pairing[int(order)] = logs_dir / name
        new_logs = [p for p in new_logs if p.name != name]
    pending = [r for r in queue if int(r["order"]) not in pairing]
    for r, p in zip(pending, new_logs):
        pairing[int(r["order"])] = p
    extra = new_logs[len(pending):]

    by_wav = {r["wav"]: r for r in manifest()}
    results = []
    print(f"logs in {logs_dir}")
    for q in queue:
        order = int(q["order"])
        p = pairing.get(order)
        if p is None:
            print(f"  #{order:<3d} {q['genre']:10s} no log yet")
            continue
        row = by_wav[q["wav"]]
        final_hist = ev.read_log(p)[-1][1]
        e = m.estimate_app(final_hist, ev.read_log3(p)[-1])
        r_live, tonic, mode, name = e["ranked"][0]
        live_rel, live_pair = score(row, (tonic, mode))
        _, off = g.run_one((row, 0.0, 20.0))
        off_rel, off_pair = score(row, off["found"]) if off else ("", "")
        print(f"  #{order:<3d} {q['genre']:10s} {Path(q['wav']).name:22s} {p.name}  live {name:10s} ({live_rel}) "
              f"| offline {off['name'] if off else '-':10s} ({off_rel})")
        results.append({"order": order, "wav": q["wav"], "genre": q["genre"], "reference": q["reference"],
                        "log_file": p.name, "live_found": name, "live_relation": live_rel,
                        "live_pair_hit": int(live_pair), "live_r": f"{r_live:.3f}", "live_votes": e["agreement"],
                        "live_confident": int(e["confident"]),
                        "offline_found": off["name"] if off else "", "offline_relation": off_rel,
                        "offline_pair_hit": int(off_pair) if off else "",
                        "offline_r": f"{off['r']:.3f}" if off else "",
                        "offline_votes": off["agree"] if off else "",
                        "offline_confident": int(off["confident"]) if off else "",
                        "collected_at": dt.datetime.now().isoformat(timespec="seconds")})
    if extra:
        print(f"  note: {len(extra)} further new log(s) have no draw: {', '.join(p.name for p in extra)}")
    if a.dry_run:
        print("(dry run: nothing saved)")
        return
    done = {r["order"] for r in results}
    write_csv(LIVE, LCOLS, live + results)
    write_csv(QUEUE, QCOLS, [q for q in queue if int(q["order"]) not in done])
    summarize(live + results)


def summarize(rows):
    labeled = [r for r in rows if not r["live_relation"].startswith("pair-")]
    if labeled:
        lw = sum(g.MIREX[r["live_relation"]] for r in labeled) / len(labeled)
        ow = sum(g.MIREX[r["offline_relation"]] for r in labeled if r["offline_relation"] in g.MIREX) / len(labeled)
        print(f"\nmajor/minor-labeled tracks: {len(labeled)}   MIREX live {lw:.3f}   offline {ow:.3f}")
    print(f"key-family hits ({len(rows)} tracks): live {sum(int(r['live_pair_hit']) for r in rows)}, "
          f"offline {sum(int(r['offline_pair_hit'] or 0) for r in rows)}")
    print(f"saved to {LIVE}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draw")
    d.add_argument("--n", type=int, default=10)
    d.add_argument("--seed", type=int)
    d.add_argument("--genres", help="comma-separated subset, e.g. country,pop")
    d.add_argument("--logs", help="simulator log folder (default: auto-detect)")
    d.add_argument("--stage", help="also copy the drawn WAVs into this folder as 001.wav, 002.wav, ... "
                                   "(blind names, easy to sync to an iPad or another machine)")
    d.set_defaults(fn=cmd_draw)
    c = sub.add_parser("collect")
    c.add_argument("--logs")
    c.add_argument("--after", help="only logs with a name after this one")
    c.add_argument("--map", action="append", help="LOGNAME=ORDER, force a pairing")
    c.add_argument("--ignore", action="append", help="LOGNAME to ignore")
    c.add_argument("--dry-run", action="store_true")
    c.set_defaults(fn=cmd_collect)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    s = sub.add_parser("skip")
    s.add_argument("order", type=int)
    s.set_defaults(fn=cmd_skip)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
