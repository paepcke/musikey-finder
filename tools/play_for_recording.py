#!/usr/bin/env python3
"""Play the T4 clips through sparky's speaker, in the T4 order, while a phone records the room. No watch involved.

Run on sparky, from the repository root, with the conda env active and sparky on its charger.

    python tools/play_for_recording.py --lufs -18 --hours 5            # the overnight playback
    python tools/play_for_recording.py --lufs -18 --limit 2            # 1-minute trial (start the recording first)

It uses the same plan (tools/data/watch_plan.csv), the same loudness normalisation and the same volume handling as
tools/watch_batch.py, plays each clip for 29 s with a 5 s pause, and writes when each clip started to
tools/data/phone_recording/play_log.csv. Safe to stop and restart: finished clips are skipped.
"""
import argparse
import atexit
import datetime as dt
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import watch_batch as wb  # noqa: E402

OUTDIR = wb.DATA / "phone_recording"
PLAYLOG = OUTDIR / "play_log.csv"
COLS = ["order", "wav", "started_at", "started_epoch", "status", "volume", "lufs", "clip_loudness_in"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--volume", type=int, default=82)
    ap.add_argument("--lufs", type=float, default=-18.0)
    ap.add_argument("--play-seconds", type=int, default=29)
    ap.add_argument("--pause", type=float, default=5.0)
    ap.add_argument("--hours", type=float)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--keep-display", action="store_true")
    a = ap.parse_args()

    wb.need_tools("afplay", "osascript", "ffmpeg", "caffeinate")
    if not wb.PLAN.exists():
        sys.exit("No plan: tools/data/watch_plan.csv is missing")
    if wb.on_ac_power() is False:
        sys.exit("sparky is on battery. Plug it in first.")
    OUTDIR.mkdir(parents=True, exist_ok=True)
    wb.RUNTXT = OUTDIR / "play.log"          # say() writes here instead of watch_run.log

    wb.keep_awake(a.keep_display)
    old_volume = wb.get_volume()
    atexit.register(lambda: old_volume is not None and wb.set_volume(old_volume))
    stop = {"now": False}
    signal.signal(signal.SIGINT, lambda *_: stop.update(now=True))
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    wb.set_volume(a.volume)

    plan = wb.read_csv(wb.PLAN)
    done = {r["order"] for r in wb.read_csv(PLAYLOG) if r["status"] in ("ok", "skipped")}
    todo = [r for r in plan if r["order"] not in done]
    if a.limit:
        todo = todo[:a.limit]
    deadline = time.time() + a.hours * 3600 if a.hours else None
    wb.say(f"playing {len(todo)} clips, volume {a.volume}, {a.lufs} LUFS (phone recording, no watch)")
    played = 0
    try:
        for item in todo:
            if stop["now"] or (deadline and time.time() > deadline):
                wb.say("stopping: " + ("interrupted" if stop["now"] else "time limit reached"))
                break
            clip, measured = wb.prepare_clip(item["wav"], a.lufs)
            if not clip:
                wb.say(f"#{item['order']} skipped (silent or unreadable): {item['wav']}")
                wb.append_csv(PLAYLOG, COLS, {"order": item["order"], "wav": item["wav"], "status": "skipped",
                                              "volume": a.volume, "lufs": a.lufs})
                continue
            t0 = time.time()
            subprocess.run(["afplay", "-t", str(a.play_seconds), str(clip)])
            wb.append_csv(PLAYLOG, COLS, {"order": item["order"], "wav": item["wav"],
                                          "started_at": f"{dt.datetime.fromtimestamp(t0):%Y-%m-%d %H:%M:%S}",
                                          "started_epoch": f"{t0:.1f}", "status": "ok", "volume": a.volume,
                                          "lufs": a.lufs, "clip_loudness_in": f"{measured:.1f}"})
            played += 1
            wb.say(f"#{item['order']}/{len(plan)} {item['group']:14s} {Path(item['wav']).name}")
            time.sleep(a.pause)
    finally:
        if old_volume is not None:
            wb.set_volume(old_volume)
            wb.say(f"volume restored to {old_volume}; {played} clips played")


if __name__ == "__main__":
    main()
