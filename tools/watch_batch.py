#!/usr/bin/env python3
"""Unattended speaker -> real Apple Watch tests on held-out clips (GTZAN test split + FMAK test split).

Run on sparky, from the repository root, with the conda env active. Plug sparky into its charger first.

    tools/watch_batch.py check                     # ~1 minute: tests the whole chain once; do this before leaving
    tools/watch_batch.py plan                      # build tools/data/watch_plan.csv (balanced across genres; one-time)
    tools/watch_batch.py run --hours 6             # the unattended run; safe to stop and restart (it resumes)
    tools/watch_batch.py status                    # how far the run got
    tools/watch_batch.py collect                   # pull the logs, pair them with the clips, score (run does this too)

The same script runs the iPhone app: put `--platform iphone` before the command, e.g.
    tools/watch_batch.py --platform iphone check --lufs -18 --where "iPhone on stand, 50 cm from laptop speakers"
    tools/watch_batch.py --platform iphone run --lufs -18 --hours 5 --where "..."
It uses the same clip plan and writes iphone_run.csv / iphone_run.log / iphone_logs/ / iphone_results.csv beside the watch files.
On the IPHONE: connect it to sparky by cable and charge it; Settings > Display & Brightness > Auto-Lock > Never; unlock it and leave it
unlocked (devicectl cannot launch an app on a locked phone); Low Power Mode and Focus/Do Not Disturb on; automatic date and time.

What `run` does for every clip:
  1. Measures the clip's loudness (ffmpeg, EBU R128) and applies a fixed gain so every clip plays at the same
     loudness (--lufs, default -14, a typical streamed song). The result is cached in tools/data/watch_clips/.
  2. Starts `afplay` and, a moment later, launches the watch app with the `-autolisten` argument
     (xcrun devicectl ... process launch), which starts a 20 s listening session without a tap.
  3. Waits for the clip to end, pauses, and goes on to the next clip.
Every 20 clips, and at the end, it copies the app's session logs off the watch (tools/data/watch_logs/), pairs each
log with the clip that was playing (by time), and writes the scored results to tools/data/watch_results.csv.
The same clips' offline results (clean file, no speaker, no microphone) are stored next to the live ones.

While it runs it keeps sparky awake (caffeinate), fixes the output volume (--volume, restored at the end),
and stops by itself if the watch stops accepting launches (so music does not play for hours into nothing).

Before leaving, on the WATCH (settings cannot be changed from here):
  * Put the watch in the same spot for the whole run, screen up, about 50 cm from sparky's speakers (where display and keyboard meet), on a tripod, screen up, and note it with --where.
  * Keep it awake and unlocked: Settings > Display & Brightness > Wake Duration > Wake for 70 Seconds; Settings > General >
    Return to Clock > Always (or After 1 Hour); and Settings > Passcode > Wrist Detection off (otherwise the watch locks as
    soon as it sits on the desk and `devicectl` can no longer launch the app). Turn Wrist Detection back on in the morning.
  * Put it on its charger or make sure it is more than 50 % charged.
  * Do not use sparky's audio meanwhile; leave Do Not Disturb on.
`check` shows whether this worked; if it does not, nothing is played for hours.
"""
import argparse
import atexit
import csv
import datetime as dt
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gtzan as g          # noqa: E402
import evaluate_logs as ev      # noqa: E402
import musikey_ref as m         # noqa: E402

REPO = g.REPO
DATA = Path(os.environ.get("MUSIKEY_DATA_DIR") or REPO / "tools" / "data")
PLAN = DATA / "watch_plan.csv"
RUNLOG = DATA / "watch_run.csv"
RUNTXT = DATA / "watch_run.log"
PULLED = DATA / "watch_logs"
RESULTS = DATA / "watch_results.csv"
CLIPS = DATA / "watch_clips"
FMAK = REPO / "test_music" / "fmak"
BUNDLE = "com.dresl.musikey.watchkitapp"
DEVICE_WORD = "Watch"          # which devicectl line to look for; --platform iphone changes it

PCOLS = ["order", "source", "wav", "genre", "group", "reference", "tonic", "mode"]
RCOLS = ["order", "started_at", "started_epoch", "status", "volume", "lufs", "clip_loudness_in"]
OCOLS = ["order", "source", "wav", "genre", "group", "reference", "volume", "lufs", "where", "log_file", "started_at",
         "live_status", "live_found", "live_relation", "live_p", "live_votes", "live_confident",
         "offline_found", "offline_relation", "offline_p", "offline_confident"]
UDID_RE = re.compile(r"\b[0-9A-F]{8}-[0-9A-F]{16}\b")
LOG_RE = re.compile(r"musikey-(\d{8})-(\d{6})\.tsv")


# ----------------------------------------------------------------------------------------------- small helpers
def sh(*cmd, timeout=90):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", "timed out")


def say(msg):
    line = f"{dt.datetime.now():%H:%M:%S} {msg}"
    print(line, flush=True)
    RUNTXT.parent.mkdir(parents=True, exist_ok=True)
    with open(RUNTXT, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def read_csv(path):
    if not Path(path).exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, cols, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def append_csv(path, cols, row):
    new = not Path(path).exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


def need_tools(*names):
    missing = [n for n in names if not shutil.which(n)]
    if missing:
        sys.exit(f"Missing on this machine: {', '.join(missing)}. This script is for sparky (macOS with Xcode and ffmpeg).")


# ------------------------------------------------------------------------------------------------ the Mac side
def get_volume():
    r = sh("osascript", "-e", "output volume of (get volume settings)")
    try:
        return int(r.stdout.strip())
    except ValueError:
        return None


def set_volume(v):
    sh("osascript", "-e", "set volume without output muted")
    sh("osascript", "-e", f"set volume output volume {int(v)}")
    return get_volume()


def on_ac_power():
    r = sh("pmset", "-g", "batt")
    return ("AC Power" in r.stdout) if r.returncode == 0 else None


def keep_awake(keep_display=False):
    flags = "-ims" + ("d" if keep_display else "")
    return subprocess.Popen(["caffeinate", flags, "-w", str(os.getpid())])


# ------------------------------------------------------------------------------------------------ the watch side
def watch_device(explicit=None):
    """The UDID of the connected physical Apple Watch (or iPhone with --platform iphone)."""
    if explicit:
        return explicit
    what = "Apple Watch" if DEVICE_WORD == "Watch" else "iPhone"
    r = sh("xcrun", "devicectl", "list", "devices")
    found = []
    for line in r.stdout.splitlines():
        if DEVICE_WORD in line and UDID_RE.search(line) and (DEVICE_WORD != "Watch" or "physical" in line):
            found.append((UDID_RE.search(line).group(0), line.strip()))
    if not found:
        sys.exit(f"No physical {what} in `xcrun devicectl list devices`. Unlock it, connect it, "
                 "and check Device Hub (Product > Destination > Manage Devices).")
    if len(found) > 1:
        sys.exit(f"Several physical devices match {DEVICE_WORD}; pass --device:\n  " + "\n  ".join(l for _, l in found))
    udid, line = found[0]
    if "connected" not in line and "available" not in line:
        sys.exit(f"The {what} is listed but not connected:\n  {line}")
    return udid


def use_platform(name):
    """Point the run at the iPhone app instead of the watch app: other bundle, device, and output files."""
    global BUNDLE, DEVICE_WORD, PULLED, RESULTS, RUNLOG, RUNTXT
    if name == "iphone":
        BUNDLE, DEVICE_WORD = "com.dresl.musikey", "iPhone"
        PULLED, RESULTS = DATA / "iphone_logs", DATA / "iphone_results.csv"
        RUNLOG, RUNTXT = DATA / "iphone_run.csv", DATA / "iphone_run.log"


def launch_app(udid, bundle):
    return sh("xcrun", "devicectl", "device", "process", "launch", "--device", udid, "--terminate-existing",
              bundle, "--", "-autolisten", timeout=60)


def pull_logs(udid, bundle):
    PULLED.mkdir(parents=True, exist_ok=True)
    r = sh("xcrun", "devicectl", "device", "copy", "from", "--device", udid, "--domain-type", "appDataContainer",
           "--domain-identifier", bundle, "--source", "Documents", "--destination", str(PULLED), timeout=170)
    return r.returncode == 0, (r.stderr or r.stdout).strip()


def pulled_names():
    return {p.name for p in PULLED.glob("musikey-*.tsv")} if PULLED.exists() else set()


def log_epoch(name):
    d, t = LOG_RE.search(name).groups()
    return dt.datetime.strptime(d + t, "%Y%m%d%H%M%S").timestamp()


# ------------------------------------------------------------------------------------------------- audio prep
def measure_lufs(path):
    r = sh("ffmpeg", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-", timeout=120)
    found = re.findall(r"\bI:\s+(-?\d+(?:\.\d+)?)\s+LUFS", r.stderr)
    return float(found[-1]) if found else None


def prepare_clip(wav, lufs):
    """A copy of the clip at the same loudness as every other clip (pure gain, no dynamics processing)."""
    src = REPO / "test_music" / wav
    out = CLIPS / f"{lufs:+.1f}" / (wav.replace("/", "__"))
    measured = measure_lufs(src)
    if measured is None or measured < -60:
        return None, measured
    if out.exists():
        return out, measured
    gain = max(min(lufs - measured, 24.0), -24.0)
    out.parent.mkdir(parents=True, exist_ok=True)
    r = sh("ffmpeg", "-y", "-nostats", "-loglevel", "error", "-i", str(src), "-af",
           f"volume={gain:.2f}dB,alimiter=limit=0.95:level=disabled", "-c:a", "pcm_s16le", str(out), timeout=120)
    return (out if r.returncode == 0 else None), measured


# -------------------------------------------------------------------------------------------------- the plan
def canon_genre(genre):
    gl = genre.strip().lower().replace("hiphop", "hip-hop")
    return "unknown genre" if gl == "unknown" else gl


def build_plan(max_per_genre, unknown_n, seed):
    import pandas as pd
    rng = random.Random(seed)
    rows = []
    gs = pd.read_csv(DATA / "gtzan_splits.csv")
    gm = pd.read_csv(REPO / "test_music" / "gtzan" / "manifest.csv")
    gt = gs.merge(gm, on=["wav", "genre"])
    gt = gt[(gt.split == "test") & gt.key.notna() & (gt.agree == 1)]
    for r in gt.itertuples():
        rows.append(dict(source="gtzan", wav="gtzan/" + r.wav, genre=r.genre, reference=r.key, tonic=r.tonic, mode=r.mode))
    fs = pd.read_csv(DATA / "fmak_splits.csv")
    fm = pd.read_csv(FMAK / "manifest.csv")
    ft = fs.merge(fm, on="fma_id")
    ft = ft[(ft.split == "test") & ft.key.notna()]
    for r in ft.itertuples():
        rows.append(dict(source="fmak", wav="fmak/" + r.wav, genre=r.genre, reference=r.key, tonic=r.tonic, mode=r.mode))
    groups = defaultdict(list)
    for r in rows:
        r["group"] = canon_genre(r["genre"])
        groups[r["group"]].append(r)
    chosen = {}
    for name, items in groups.items():
        items.sort(key=lambda r: r["wav"])
        rng.shuffle(items)
        cap = unknown_n if name == "unknown genre" else max_per_genre
        chosen[name] = items[:cap]
    names = sorted(chosen)
    rng.shuffle(names)
    plan = []
    while any(chosen.values()):          # round robin, so an interrupted run is still balanced
        for n in names:
            if chosen[n]:
                plan.append(chosen[n].pop())
    for i, r in enumerate(plan, 1):
        r["order"] = i
    return plan


def cmd_plan(a):
    plan = build_plan(a.max_per_genre, a.unknown, a.seed)
    write_csv(PLAN, PCOLS, plan)
    by = defaultdict(int)
    for r in plan:
        by[r["group"]] += 1
    print(f"{len(plan)} clips written to {PLAN}")
    for k, v in sorted(by.items(), key=lambda kv: -kv[1]):
        print(f"  {k:15s} {v}")
    per = a.play_seconds + a.pause + 8
    print(f"About {len(plan) * per / 3600:.1f} hours at roughly {per:.0f} s per clip.")


# ------------------------------------------------------------------------------------------------- scoring
def offline_lookup():
    out = {}
    for path, key in ((DATA / "gtzan_eval.csv", "gtzan/"), (DATA / "fmak_eval_mlp.csv", "fmak/")):
        for r in read_csv(path):
            out[key + r["wav"]] = {"found": r["found"], "relation": r["relation"],
                                   "p": r.get("p") or r.get("r"), "confident": r["confident"]}
    return out


def pair_and_score(where, window=(-10.0, 35.0)):
    plan = {int(r["order"]): r for r in read_csv(PLAN)}
    runs = [r for r in read_csv(RUNLOG) if r["status"] == "ok"]
    logs = sorted(pulled_names())
    offline = offline_lookup()
    taken, results = set(), []
    for run in runs:
        item = plan.get(int(run["order"]))
        if not item:
            continue
        t0 = float(run["started_epoch"])
        cands = [n for n in logs if n not in taken and window[0] <= log_epoch(n) - t0 <= window[1]]
        base = {"order": item["order"], "source": item["source"], "wav": item["wav"], "genre": item["genre"],
                "group": item["group"], "reference": item["reference"], "volume": run["volume"], "lufs": run["lufs"],
                "where": where, "started_at": run["started_at"]}
        off = offline.get(item["wav"], {})
        base.update(offline_found=off.get("found", ""), offline_relation=off.get("relation", ""),
                    offline_p=off.get("p", ""), offline_confident=off.get("confident", ""))
        if not cands:
            results.append({**base, "live_status": "no_log"})
            continue
        name = min(cands, key=lambda n: abs(log_epoch(n) - t0))
        taken.add(name)
        p = PULLED / name
        rows = ev.read_log(p)
        if not rows:
            results.append({**base, "log_file": name, "live_status": "no_estimate"})
            continue
        e = m.estimate_app(rows[-1][1], ev.read_log3(p)[-1])
        r_live, tonic, mode, found = e["ranked"][0]
        rel = g.relation((tonic, mode), (g.PC[item["tonic"]], item["mode"]))
        results.append({**base, "log_file": name, "live_status": "ok", "live_found": found, "live_relation": rel,
                        "live_p": f"{r_live:.3f}", "live_votes": e["agreement"], "live_confident": int(e["confident"])})
    write_csv(RESULTS, OCOLS, results)
    return results


def summarize(results):
    n = len(results)
    ok = [r for r in results if r["live_status"] == "ok"]
    quiet = sum(r["live_status"] == "no_estimate" for r in results)
    nolog = sum(r["live_status"] == "no_log" for r in results)
    print(f"\n{n} clips played: {len(ok)} with an estimate, {quiet} with no estimate (too quiet), {nolog} without a log.")
    if ok:
        mx = sum(g.MIREX[r["live_relation"]] for r in ok) / len(ok)
        ex = sum(r["live_relation"] == "exact" for r in ok) / len(ok)
        off = [r for r in ok if r["offline_relation"] in g.MIREX]
        ox = sum(g.MIREX[r["offline_relation"]] for r in off) / len(off) if off else float("nan")
        print(f"live: exact {ex:.1%}, MIREX {mx:.3f}   (same clips, clean file: MIREX {ox:.3f})")
    print(f"saved to {RESULTS}")


def cmd_collect(a):
    need_tools("xcrun")
    udid = watch_device(a.device)
    ok, msg = pull_logs(udid, BUNDLE)
    say("pulled logs from the watch" if ok else f"pull failed: {msg}")
    summarize(pair_and_score(a.where))


# --------------------------------------------------------------------------------------------------- check
def cmd_check(a):
    need_tools("xcrun", "afplay", "osascript", "ffmpeg", "caffeinate")
    udid = watch_device(a.device)
    print(f"watch {udid}")
    ac = on_ac_power()
    print("power: " + ("AC (good)" if ac else ("BATTERY: plug sparky in, caffeinate cannot hold off sleep on battery"
                                                if ac is False else "unknown")))
    if not PLAN.exists():
        cmd_plan(argparse.Namespace(max_per_genre=40, unknown=40, seed=20261220,
                                    play_seconds=a.play_seconds, pause=a.pause))
    first = read_csv(PLAN)[0]
    clip, measured = prepare_clip(first["wav"], a.lufs)
    if not clip:
        sys.exit(f"Could not prepare {first['wav']} (measured {measured}).")
    print(f"clip {first['wav']}: {measured:.1f} LUFS -> {a.lufs:.1f} LUFS")
    ok, msg = pull_logs(udid, BUNDLE)
    if not ok:
        sys.exit(f"Could not read the app's data container on the watch: {msg}")
    before = pulled_names()
    old = get_volume()
    atexit.register(lambda: old is not None and set_volume(old))
    print(f"volume {old} -> {set_volume(a.volume)}; playing and launching the app (about 40 s)...")
    player = subprocess.Popen(["afplay", "-t", str(a.play_seconds), str(clip)])
    t0 = time.time()
    time.sleep(0.4)
    r = launch_app(udid, BUNDLE)
    print(f"launch took {time.time() - t0:.1f} s")
    if r.returncode:
        player.terminate()
        sys.exit("The app could not be launched on the watch. Is it unlocked, awake and on Wrist Detection off?\n"
                 + (r.stderr or r.stdout).strip())
    player.wait()
    time.sleep(3)
    ok, msg = pull_logs(udid, BUNDLE)
    new = sorted(pulled_names() - before)
    if not new:
        sys.exit("No new session log appeared on the watch. The app launched but wrote nothing: probably the screen went "
                 "dark and the app was suspended. Check Wake Duration and Return to Clock on the watch.")
    name = new[-1]
    rows = ev.read_log(PULLED / name)
    skew = log_epoch(name) - t0
    print(f"new log {name}: {len(rows)} estimates; log time minus launch time {skew:+.1f} s "
          f"({'fine' if -10 < skew < 20 else 'CLOCKS DIFFER: set the watch and Mac to automatic time'})")
    if not rows:
        print("The app listened but produced no estimate: the clip was not loud enough at the watch. "
              "Move the watch closer or raise --volume/--lufs.")
    else:
        e = m.estimate_app(rows[-1][1], ev.read_log3(PULLED / name)[-1])
        print(f"estimate {e['ranked'][0][3]} p={e['ranked'][0][0]:.2f}; reference {first['reference']}")
    print("\nCHECK PASSED: the chain works end to end." if rows else "\nCHECK INCOMPLETE: see above.")


# ----------------------------------------------------------------------------------------------------- run
def cmd_status(a):
    plan, runs = read_csv(PLAN), read_csv(RUNLOG)
    done = {r["order"] for r in runs if r["status"] == "ok"}
    print(f"plan {len(plan)} clips, played {len(done)}, remaining {len(plan) - len(done)}")
    res = read_csv(RESULTS)
    if res:
        summarize(res)
    if RUNTXT.exists():
        print("\nlast lines of the run log:")
        print("".join(RUNTXT.read_text(encoding="utf-8").splitlines(True)[-8:]))


def cmd_run(a):
    need_tools("xcrun", "afplay", "osascript", "ffmpeg", "caffeinate")
    if not PLAN.exists():
        sys.exit("No plan yet: run  tools/watch_batch.py plan")
    udid = watch_device(a.device)
    if on_ac_power() is False:
        sys.exit("sparky is on battery. Plug it in; the run takes hours and caffeinate cannot prevent sleep on battery.")
    keep_awake(a.keep_display)
    old_volume = get_volume()
    atexit.register(lambda: old_volume is not None and set_volume(old_volume))
    stop = {"now": False}
    signal.signal(signal.SIGINT, lambda *_: stop.update(now=True))
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    set_volume(a.volume)

    plan = read_csv(PLAN)
    done = {r["order"] for r in read_csv(RUNLOG) if r["status"] in ("ok", "skipped")}
    todo = [r for r in plan if r["order"] not in done]
    if a.limit:
        todo = todo[:a.limit]
    deadline = time.time() + a.hours * 3600 if a.hours else None
    say(f"run: {len(todo)} clips to go, volume {a.volume}, {a.lufs} LUFS, watch {udid}, where: {a.where or '(not given)'}")
    fails, played = 0, 0
    try:
        for item in todo:
            if stop["now"] or (deadline and time.time() > deadline):
                say("stopping: " + ("interrupted" if stop["now"] else "time limit reached"))
                break
            clip, measured = prepare_clip(item["wav"], a.lufs)
            if not clip:
                say(f"#{item['order']} skipped (silent or unreadable): {item['wav']}")
                append_csv(RUNLOG, RCOLS, {"order": item["order"], "status": "skipped", "volume": a.volume, "lufs": a.lufs})
                continue
            player = subprocess.Popen(["afplay", "-t", str(a.play_seconds), str(clip)])
            t0 = time.time()
            time.sleep(0.4)
            r = launch_app(udid, BUNDLE)
            if r.returncode:
                time.sleep(8)
                r = launch_app(udid, BUNDLE)
            started = f"{dt.datetime.fromtimestamp(t0):%Y-%m-%d %H:%M:%S}"
            if r.returncode:
                player.terminate()
                fails += 1
                say(f"#{item['order']} LAUNCH FAILED ({fails} in a row): {(r.stderr or r.stdout).strip()[:200]}")
                append_csv(RUNLOG, RCOLS, {"order": item["order"], "started_at": started, "started_epoch": f"{t0:.1f}",
                                           "status": "launch_failed", "volume": a.volume, "lufs": a.lufs})
                if fails >= 3:
                    say("stopping: the watch does not accept launches (locked, asleep or disconnected?)")
                    break
                time.sleep(20)
                continue
            fails = 0
            player.wait()
            played += 1
            append_csv(RUNLOG, RCOLS, {"order": item["order"], "started_at": started, "started_epoch": f"{t0:.1f}",
                                       "status": "ok", "volume": a.volume, "lufs": a.lufs,
                                       "clip_loudness_in": f"{measured:.1f}"})
            say(f"#{item['order']}/{len(plan)} {item['group']:14s} {Path(item['wav']).name}")
            if played % a.pull_every == 0:
                ok, msg = pull_logs(udid, BUNDLE)
                if ok:
                    pair_and_score(a.where)
                else:
                    say(f"pull failed (will retry later): {msg[:150]}")
            time.sleep(a.pause)
    finally:
        say("finishing: collecting logs")
        ok, msg = pull_logs(udid, BUNDLE)
        say("pulled logs" if ok else f"final pull failed: {msg[:150]}; run `tools/watch_batch.py collect` later")
        if ok:
            summarize(pair_and_score(a.where))
        if old_volume is not None:
            set_volume(old_volume)
            say(f"volume restored to {old_volume}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--device", help="device UDID (default: the connected physical Apple Watch, or iPhone with --platform iphone)")
    ap.add_argument("--platform", choices=["watch", "iphone"], default="watch",
                    help="which app to test (default watch); give it before the command")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--volume", type=int, default=82, help="sparky output volume 0-100 (default 82, as in the Minuet tests)")
        p.add_argument("--lufs", type=float, default=-14.0,
                       help="loudness every clip is played at (default -14, a typical streamed song; the quiet Minuet video was -21.6)")
        p.add_argument("--play-seconds", type=int, default=29)
        p.add_argument("--pause", type=float, default=5.0)
        p.add_argument("--where", default="", help="free text stored with the results, e.g. 'watch on tripod, 50 cm from laptop speakers'")

    c = sub.add_parser("check")
    common(c)
    c.set_defaults(fn=cmd_check)
    p = sub.add_parser("plan")
    p.add_argument("--max-per-genre", type=int, default=40)
    p.add_argument("--unknown", type=int, default=40, help="clips from FMAK tracks whose genre is unknown")
    p.add_argument("--seed", type=int, default=20261220)
    p.add_argument("--play-seconds", type=int, default=29)
    p.add_argument("--pause", type=float, default=5.0)
    p.set_defaults(fn=cmd_plan)
    r = sub.add_parser("run")
    common(r)
    r.add_argument("--hours", type=float, help="stop after this many hours (default: play the whole plan)")
    r.add_argument("--limit", type=int, help="play at most this many clips (for a short trial)")
    r.add_argument("--pull-every", type=int, default=20)
    r.add_argument("--keep-display", action="store_true", help="also keep sparky's display on")
    r.set_defaults(fn=cmd_run)
    s = sub.add_parser("status")
    s.set_defaults(fn=cmd_status)
    cl = sub.add_parser("collect")
    cl.add_argument("--where", default="")
    cl.set_defaults(fn=cmd_collect)
    a = ap.parse_args()
    use_platform(a.platform)
    a.fn(a)


if __name__ == "__main__":
    main()
