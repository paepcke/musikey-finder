#!/usr/bin/env python3
"""Hands-free batch of speaker -> microphone -> watch-simulator tests on random GTZAN tracks.

Run on sparky, from the repository root, with the conda env active and the watch simulator booted:

    tools/gtzan_batch.py --n 10                  # draw 10 random tracks, play and listen to each, score them
    tools/gtzan_batch.py --n 10 --volume 40      # also fix the Mac's output volume first (keeps runs comparable)
    tools/gtzan_batch.py --n 3 --dry-run         # draw nothing; just check the simulator and app are found

For each track it starts `afplay` (a few seconds longer than the 20 s listen window) and launches the
watch app in the simulator with the `-autolisten` argument, which starts listening without a tap. The app
stops itself after 20 s and writes its usual log. At the end it pairs the new logs with the draws
(see tools/gtzan_live.py) and appends the scored results to tools/data/gtzan_live.csv.

Do not use the Mac's audio (video calls, music) while a batch runs.
"""
import argparse
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gtzan_live as gl  # noqa: E402

BUNDLE_CANDIDATES = ("com.dresl.musikey.watchkitapp", "com.dresl.musikey")


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def watch_udid():
    out = sh("xcrun", "simctl", "list", "devices", "booted").stdout
    found = []
    for line in out.splitlines():
        m = re.search(r"\(([0-9A-F-]{36})\) \(Booted\)", line)
        if m and "Watch" in line:
            found.append((m.group(1), line.strip()))
    if not found:
        sys.exit("No booted Apple Watch simulator found. Boot one (Xcode > Open Developer Tool > Simulator) "
                 "or pass --udid.")
    if len(found) > 1:
        sys.exit("Several Apple Watch simulators are booted; pass --udid for the one Xcode runs the app on:\n  "
                 + "\n  ".join(line for _, line in found))
    return found[0][0]


def bundle_id(udid, explicit):
    if explicit:
        return explicit
    apps = sh("xcrun", "simctl", "listapps", udid).stdout
    found = set(re.findall(r'CFBundleIdentifier = "?([\w.-]+)"?;', apps))
    for cand in BUNDLE_CANDIDATES:
        if cand in found:
            return cand
    sys.exit(f"The musikey app is not installed on simulator {udid} (looked for {BUNDLE_CANDIDATES}). "
             "Run it once from Xcode, or pass --bundle.")


def app_logs_dir(udid, bundle):
    """The app's Documents folder in THIS simulator (each simulator device has its own container)."""
    r = sh("xcrun", "simctl", "get_app_container", udid, bundle, "data")
    if r.returncode:
        sys.exit(f"Could not locate the app's data container: {r.stderr.strip()}")
    return Path(r.stdout.strip()) / "Documents"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--genres", help="comma-separated subset, e.g. country,pop")
    ap.add_argument("--udid", help="watch simulator UDID (default: the booted Apple Watch simulator)")
    ap.add_argument("--bundle", help="app bundle id (default: auto-detect)")
    ap.add_argument("--volume", type=int, help="set the Mac output volume (0-100) before starting")
    ap.add_argument("--play-seconds", type=int, default=24, help="how long afplay plays each track")
    ap.add_argument("--pause", type=float, default=4.0, help="seconds between tracks")
    ap.add_argument("--dry-run", action="store_true", help="only check that everything is in place")
    a = ap.parse_args()

    if not shutil.which("afplay") or not shutil.which("xcrun"):
        sys.exit("This needs macOS (afplay and xcrun).")
    udid = a.udid or watch_udid()
    bundle = bundle_id(udid, a.bundle)
    print(f"simulator {udid}, app {bundle}")
    if a.dry_run:
        print("Everything found. (dry run: nothing played)")
        return
    if a.volume is not None:
        sh("osascript", "-e", f"set volume output volume {a.volume}")

    logs_dir = app_logs_dir(udid, bundle)
    print(f"logs will appear in {logs_dir}")
    gl.cmd_draw(SimpleNamespace(n=a.n, seed=a.seed, genres=a.genres, logs=str(logs_dir), stage=None))
    new = gl.read_csv(gl.QUEUE)[-a.n:]
    logs_before = {p.name for p in logs_dir.glob("musikey-*.tsv")}

    print("\nStarting. Hands off the Mac's audio.\n")
    for i, q in enumerate(new, 1):
        wav = gl.g.GTZAN / q["wav"]
        sh("xcrun", "simctl", "terminate", udid, bundle)
        player = subprocess.Popen(["afplay", "-t", str(a.play_seconds), str(wav)])
        time.sleep(0.3)
        r = sh("xcrun", "simctl", "launch", "--terminate-running-process", udid, bundle, "-autolisten")
        if r.returncode:
            player.terminate()
            sys.exit(f"Could not launch the app: {r.stderr.strip() or r.stdout.strip()}")
        player.wait()
        sh("xcrun", "simctl", "terminate", udid, bundle)
        print(f"  [{i}/{len(new)}] #{q['order']} done")
        time.sleep(a.pause)

    fresh = sorted(p.name for p in logs_dir.glob("musikey-*.tsv") if p.name not in logs_before)
    print(f"\n{len(fresh)} new logs for {len(new)} tracks.")
    dry = len(fresh) != len(new)
    if dry:
        print("The counts differ, so the pairing is uncertain: showing it without saving.\n"
              "Check it, then run tools/gtzan_live.py collect (with --map/--ignore if needed).")
    # Pair this batch's logs with this batch's draws explicitly, so older unplayed draws can't steal them.
    pairs = [f"{name}={q['order']}" for name, q in zip(fresh, new)] if not dry else None
    gl.cmd_collect(SimpleNamespace(logs=str(logs_dir), after=None, map=pairs, ignore=None, dry_run=dry))


if __name__ == "__main__":
    main()
