#!/usr/bin/env python3
"""Score the T4 clips as recorded by a phone (Voice Memos) while sparky played them (tools/play_for_recording.py).

Run from the repository root with the conda env active:

    python tools/analyze_phone_recording.py align     # find where each clip starts in the recording
    python tools/analyze_phone_recording.py score     # estimate the key of each aligned clip, compare with the references

Inputs : tools/data/phone_recording/overnight.m4a (the recording), play_log.csv (when sparky started each clip),
         tools/data/watch_plan.csv and watch_results.csv (references and the file/watch results of T4),
         tools/data/watch_clips/-18.0/*.wav (the clips as played).
Outputs: tools/data/phone_recording/alignment.csv and phone_results.csv; a scratch copy of the decoded recording
         (raw 48 kHz mono, about 1.8 GB, in $MUSIKEY_SCRATCH or the system temp dir).
Windows: "0-20" analyses seconds 0 to 20 of each clip as heard, "2-22" seconds 2 to 22 (the watch app's window began about
         2 s into the clip). Same front ends and model as the app and as the file analysis (musikey_ref.histogram3 + estimate_app).
"""
import csv
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import musikey_ref as m          # noqa: E402
import evaluate_logs as ev       # noqa: E402

REPO = Path(__file__).resolve().parent.parent
D = REPO / "tools" / "data"
PR = D / "phone_recording"
REC = PR / "overnight.m4a"
RAW = Path(os.environ.get("MUSIKEY_SCRATCH") or tempfile.gettempdir()) / "musikey_phone_rec.raw"
SR = 48000
ENV_HZ = 20                       # envelope resolution used for alignment
CLIPS = D / "watch_clips" / "-18.0"
MIREX = {"exact": 1.0, "fifth": 0.5, "relative": 0.3, "parallel": 0.2, "other": 0.0, "none": 0.0}


def read_csv(p):
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def decode():
    if not RAW.exists() or RAW.stat().st_mtime < REC.stat().st_mtime:
        subprocess.run(["ffmpeg", "-y", "-nostats", "-loglevel", "error", "-i", str(REC), "-f", "s16le", "-ac", "1",
                        "-ar", str(SR), str(RAW)], check=True)
    return np.memmap(RAW, dtype="<i2", mode="r")


def envelope(x, hz=ENV_HZ, sr=SR):
    """Log-ish short-time RMS envelope at `hz`."""
    step = sr // hz
    n = len(x) // step
    out = np.empty(n, dtype=np.float32)
    for i in range(0, n, 20000):
        blk = np.asarray(x[i * step:min(n, i + 20000) * step], dtype=np.float32).reshape(-1, step) / 32768.0
        out[i:i + len(blk)] = np.sqrt((blk ** 2).mean(axis=1))
    return np.log10(out + 1e-4)


def clip_samples(wav):
    out = CLIPS / wav.replace("/", "__")
    r = subprocess.run(["ffmpeg", "-nostats", "-loglevel", "error", "-t", "29", "-i", str(out), "-f", "s16le", "-ac", "1",
                        "-ar", str(SR), "-"], capture_output=True)
    return np.frombuffer(r.stdout, dtype="<i2")


def xcorr_peak(sig, ref, lo, hi):
    """Lag (in samples of the envelope) in [lo, hi) maximising the normalised correlation of ref inside sig."""
    best, arg = -2.0, None
    r = (ref - ref.mean()) / (ref.std() + 1e-9)
    for lag in range(lo, hi):
        if lag < 0 or lag + len(ref) > len(sig):
            continue
        s = sig[lag:lag + len(ref)]
        c = float(np.dot((s - s.mean()) / (s.std() + 1e-9), r)) / len(ref)
        if c > best:
            best, arg = c, lag
    return arg, best


def align():
    x = decode()
    print(f"recording: {len(x) / SR:.0f} s")
    rec_env = envelope(x)
    log = [r for r in read_csv(PR / "play_log.csv") if r["status"] == "ok"]
    t0 = float(log[0]["started_epoch"])
    # 1. one global offset between sparky's clock and the recording: use the first clips on a coarse scan
    ref_first = envelope(clip_samples(log[0]["wav"]))
    lag0, c0 = xcorr_peak(rec_env, ref_first, 0, int(900 * ENV_HZ))
    print(f"clip 1 found {lag0 / ENV_HZ:.2f} s into the recording (corr {c0:.2f})")
    offset = lag0 / ENV_HZ                      # recording time of the first clip start
    rows = []
    drift_prev = 0.0
    for r in log:
        pred = offset + (float(r["started_epoch"]) - t0) + drift_prev
        ref = envelope(clip_samples(r["wav"]))
        lo = int((pred - 4) * ENV_HZ)
        hi = int((pred + 4) * ENV_HZ)
        lag, c = xcorr_peak(rec_env, ref, lo, hi)
        start = lag / ENV_HZ if lag is not None else float("nan")
        if lag is not None and c > 0.5:
            drift_prev = start - (offset + (float(r["started_epoch"]) - t0))
        rows.append({"order": r["order"], "wav": r["wav"], "pred_start": f"{pred:.2f}", "start": f"{start:.2f}", "corr": f"{c:.3f}"})
    # 2. the two clocks differ by a constant plus a tiny drift: fit that line to the clips that matched well, then
    #    refine every clip within +-0.7 s of the line (a clip with no usable match simply keeps the line's value)
    tt = np.array([float(r["started_epoch"]) - t0 for r in log])
    st = np.array([float(r["start"]) for r in rows])
    cc = np.array([float(r["corr"]) for r in rows])
    good = cc > 0.7
    slope, icpt = np.polyfit(tt[good], st[good], 1)
    for _ in range(3):
        res = st - (slope * tt + icpt)
        good = (cc > 0.5) & (np.abs(res) < 1.0)
        slope, icpt = np.polyfit(tt[good], st[good], 1)
    res = st[good] - (slope * tt[good] + icpt)
    print(f"clock line: recording time = {slope:.6f} * sparky time + {icpt:.2f} s, fitted on {int(good.sum())} clips, "
          f"residual sd {res.std():.2f} s (max {np.abs(res).max():.2f} s)")
    for i, r in enumerate(log):
        pred = slope * tt[i] + icpt
        ref = envelope(clip_samples(r["wav"]))
        lag, c = xcorr_peak(rec_env, ref, int((pred - 0.7) * ENV_HZ), int((pred + 0.7) * ENV_HZ) + 1)
        rows[i]["pred_start"] = f"{pred:.2f}"
        rows[i]["start"] = f"{lag / ENV_HZ:.2f}" if (lag is not None and c > 0.5) else f"{pred:.2f}"
        rows[i]["corr"] = f"{c:.3f}"
        rows[i]["matched"] = int(lag is not None and c > 0.5)
    with open(PR / "alignment.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    cs = np.array([float(r["corr"]) for r in rows])
    print(f"{len(rows)} clips aligned; refined correlation: min {cs.min():.2f}, 5th percentile {np.percentile(cs, 5):.2f}, "
          f"median {np.median(cs):.2f}; {int((cs < 0.5).sum())} below 0.5 (placed on the clock line instead)")
    dv = np.array([float(r["start"]) - float(r["pred_start"]) for r in rows])
    print(f"start minus line: min {dv.min():.2f} s, max {dv.max():.2f} s, sd {dv.std():.2f} s")


def score():
    x = decode()
    al = {r["order"]: r for r in read_csv(PR / "alignment.csv")}
    res = {r["order"]: r for r in read_csv(D / "watch_results.csv")}
    plan = {r["order"]: r for r in read_csv(D / "watch_plan.csv")}
    out = []
    for order, a in al.items():
        if order not in plan:
            continue
        p = plan[order]
        row = {"order": order, "source": p["source"], "wav": p["wav"], "genre": p["genre"], "group": p["group"],
               "reference": p["reference"], "corr": a["corr"], "start": a["start"]}
        for name, off in (("0_20", 0.0), ("2_22", 2.0)):
            s = int((float(a["start"]) + off) * SR)
            seg = np.asarray(x[s:s + 20 * SR], dtype=np.float32) / 32768.0
            m.SR = float(SR)
            m.FRAME = 16384
            sums, frames = m.histogram3(seg)
            if frames == 0:
                row.update({f"{name}_found": "", f"{name}_relation": "none", f"{name}_p": "", f"{name}_confident": ""})
                continue
            est = m.estimate_app(sums[0], sums)
            top = est["ranked"][0]
            tonic, mode = top[1], top[2]
            rel = ev.relation((tonic, mode), ev.parse_key(p["reference"]))
            row.update({f"{name}_found": top[3], f"{name}_relation": rel, f"{name}_p": f"{top[0]:.3f}",
                        f"{name}_confident": int(est["confident"])})
        r = res.get(order)
        if r:
            row.update({"watch_relation": r["live_relation"] if r["live_status"] == "ok" else "none",
                        "file_relation": r["offline_relation"]})
        out.append(row)
    cols = list(out[0])
    for r in out:
        for c in r:
            if c not in cols:
                cols.append(c)
    with open(PR / "phone_results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, restval="")
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} clips scored -> {PR / 'phone_results.csv'}")
    for name in ("0_20", "2_22", None):
        key = f"{name}_relation" if name else None
        for label, k in (("phone " + (name or ""), key), ("watch", "watch_relation"), ("file", "file_relation")):
            if name is None and label.startswith("phone"):
                continue
            if name is not None and label != f"phone {name}":
                continue
            rows = [r for r in out if r.get(k)]
            n = len(rows)
            ex = sum(r[k] == "exact" for r in rows)
            sc = sum(MIREX.get(r[k], 0.0) for r in rows) / n
            print(f"{label:12s} n={n}  exact {100 * ex / n:.1f}%  MIREX {sc:.3f}")


if __name__ == "__main__":
    {"align": align, "score": score}[sys.argv[1] if len(sys.argv) > 1 else "align"]()
