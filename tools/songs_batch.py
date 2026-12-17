#!/usr/bin/env python3
"""Semi-automatic live test of your own songs at FIXED start offsets, through the Mac's speaker into the
watch simulator. Run on sparky, from the repository root, with the watch simulator booted:

    tools/songs_batch.py                      # every song in tools/data/songs.csv at 60 s and 120 s
    tools/songs_batch.py --offsets 45,90      # other start offsets (seconds into the song)
    tools/songs_batch.py --only Wayfaring     # songs whose title contains this text
    tools/songs_batch.py --dry-run            # check the simulator and app only

For each song and offset the script opens the YouTube link at that time (&t=...). You click play if the
browser does not start by itself (and skip an ad if one appears), then press Enter once the music is audible.
The script then launches the watch app with -autolisten, waits for the listen window to pass, and adds a row
to tools/data/sessions.csv for the new log right away (with a start_sec column), so Ctrl-C loses nothing. It ends by running tools/evaluate_logs.py.
Pause the video afterwards, as the script asks.
"""
import argparse
import csv
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtzan_batch as gb  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"


def append_row(path, row):
    """Add one row to sessions.csv right away (a Ctrl-C later loses nothing)."""
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
    names = list(rows[0].keys())
    if "start_sec" not in names:
        names.append("start_sec")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=names, extrasaction="ignore", restval="")
        w.writeheader()
        w.writerows(rows + [row])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offsets", default="60,120")
    ap.add_argument("--only")
    ap.add_argument("--udid")
    ap.add_argument("--bundle")
    ap.add_argument("--volume", type=int, help="set the Mac output volume (0-100) first")
    ap.add_argument("--listen-seconds", type=int, default=24, help="how long to wait while the app listens")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if not shutil.which("xcrun") or not shutil.which("open"):
        sys.exit("This needs macOS (xcrun, open).")
    udid = a.udid or gb.watch_udid()
    bundle = gb.bundle_id(udid, a.bundle)
    logs_dir = gb.app_logs_dir(udid, bundle)
    print(f"simulator {udid}, app {bundle}\nlogs: {logs_dir}")
    songs = list(csv.DictReader(open(DATA / "songs.csv", encoding="utf-8")))
    if a.only:
        songs = [s for s in songs if a.only.lower() in s["title"].lower()]
    offsets = [int(x) for x in a.offsets.split(",")]
    if a.dry_run:
        print(f"Everything found. Would test {len(songs)} songs at offsets {offsets}.")
        return
    if a.volume is not None:
        gb.sh("osascript", "-e", f"set volume output volume {a.volume}")

    sessions_path = DATA / "sessions.csv"
    new_rows = []
    for s in songs:
        for off in offsets:
            url = re.sub(r"[&?]t=\d+s?", "", s["url"]) + f"&t={off}s"
            print(f"\n== {s['title']} from {off} s ==")
            subprocess.run(["open", url])
            input("Click play if needed (skip any ad). When the music is audible, press Enter... ")
            before = {p.name for p in logs_dir.glob("musikey-*.tsv")}
            gb.sh("xcrun", "simctl", "terminate", udid, bundle)
            r = gb.sh("xcrun", "simctl", "launch", "--terminate-running-process", udid, bundle, "-autolisten")
            if r.returncode:
                sys.exit(f"Could not launch the app: {r.stderr.strip() or r.stdout.strip()}")
            time.sleep(a.listen_seconds)
            gb.sh("xcrun", "simctl", "terminate", udid, bundle)
            fresh = sorted(p.name for p in logs_dir.glob("musikey-*.tsv") if p.name not in before)
            if len(fresh) != 1:
                print(f"  expected 1 new log, found {len(fresh)}: {fresh}. Not recorded; check by hand.")
                input("Pause the video, then press Enter... ")
                continue
            log = fresh[0]
            (DATA / log).write_bytes((logs_dir / log).read_bytes())
            print(f"  log {log} copied to tools/data/")
            new_rows.append({"log_file": log, "title": f"{s['title']} @{off}s", "reference_key": s["reference_key"],
                             "reference_status": s["reference_status"], "reference_source": s["reference_source"],
                             "url": url, "playback": "sparky browser + speaker, simulator mic",
                             "start_sec": str(off),
                             "notes": "fixed-offset run (songs_batch.py), learned-model app"})
            append_row(sessions_path, new_rows[-1])
            print("  recorded in tools/data/sessions.csv")
            input("Pause the video, then press Enter... ")

    subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "evaluate_logs.py")])


if __name__ == "__main__":
    main()
