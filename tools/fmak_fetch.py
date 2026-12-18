#!/usr/bin/env python3
"""Fetch the FMAKv2 key/mode annotations and the matching FMA audio into test_music/fmak/.

FMAKv2: 5489 Free Music Archive songs, 17 genres, song-level key + mode (one expert annotator), CC BY 4.0
(https://zenodo.org/records/12759100). The audio comes from the FMA dataset (https://github.com/mdeff/fma), whose
`fma_large.zip` holds 30 s clips (about 93 GB). This script does NOT download the whole zip: it reads only the needed
tracks with HTTP range requests (python package `remotezip`), converts each to 22.05 kHz mono 16-bit WAV (the same
format as GTZAN here) and writes test_music/fmak/manifest.csv.

Run from the project root, with the conda env active (add the dependencies once: pip install remotezip pandas):

    python tools/fmak_fetch.py probe              # download the small files, check the server, show what would happen
    python tools/fmak_fetch.py fetch --limit 20   # try 20 tracks first
    python tools/fmak_fetch.py fetch              # everything (resumable: existing WAVs are skipped)

Needs ffmpeg (brew install ffmpeg) or macOS afconvert for the mp3 -> wav step. About 7 GB of disk for the WAVs.
FMA audio is under each artist's own license; keep it out of git (test_music/**/*.wav is already ignored).
"""
import argparse
import csv
import io
import shutil
import subprocess
import sys
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEST = REPO / "test_music" / "fmak"
ANN_URL = "https://zenodo.org/records/12759100/files/fmakv2.csv?download=1"
META_URL = "https://os.unil.cloud.switch.ch/fma/fma_metadata.zip"
LARGE_URL = "https://os.unil.cloud.switch.ch/fma/fma_large.zip"
PC_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT = {"DB": 1, "EB": 3, "GB": 6, "AB": 8, "BB": 10}


def download(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 0:
        return path
    print(f"downloading {url}")
    urllib.request.urlretrieve(url, path)
    return path


def parse_key_mode(v):
    """'F# Major' / 'Bb minor' -> (pitch class, 'major'|'minor'); (None, None) if unparseable."""
    s = str(v).strip().replace("\u266f", "#").replace("\u266d", "b")
    parts = s.split()
    if len(parts) < 2:
        return None, None
    name = parts[0][0].upper() + parts[0][1:]
    if name.upper() in FLAT and name[1:] == "b":
        pc = FLAT[name.upper()]
    elif name in PC_NAMES:
        pc = PC_NAMES.index(name)
    else:
        return None, None
    m = parts[1].lower()
    mode = "major" if m.startswith("maj") else "minor" if m.startswith("min") else None
    return (pc, mode) if mode else (None, None)


def read_annotations(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    cols = list(rows[0].keys())
    idc, kmc = "track_id", "key_and_mode"
    if idc not in cols or kmc not in cols:
        sys.exit(f"Unexpected columns {cols}")
    out = []
    for r in rows:
        pc, mode = parse_key_mode(r[kmc])
        tid = "".join(ch for ch in str(r[idc]) if ch.isdigit())
        if tid and mode:
            out.append({"id": int(tid), "pc": pc, "mode": mode})
    return cols, idc, [kmc], [kmc], rows, out


def load_genres():
    """track id -> (genre_top, subset) from fma_metadata.zip/tracks.csv (3 header rows), read with range requests."""
    import pandas as pd
    from remotezip import RemoteZip
    cache = DEST / "_cache" / "fma_tracks_main.csv"      # (an earlier version cached raw_tracks.csv as tracks.csv: wrong file)
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        print("reading fma_metadata/tracks.csv from the FMA server (only that member is fetched)")
        with RemoteZip(META_URL) as z:
            member = next(n for n in z.namelist() if n.split("/")[-1] == "tracks.csv")   # not raw_tracks.csv
            cache.write_bytes(z.read(member))
    with open(cache, newline="", encoding="utf-8") as f:
        rd = csv.reader(f)
        h0, h1 = next(rd), next(rd)
    # forward-fill the top header level (blank cells inherit the previous group name)
    top, cur = [], ""
    for x in h0:
        cur = x or cur
        top.append(cur)
    gi = next(i for i, (a, b) in enumerate(zip(top, h1)) if (a, b) == ("track", "genre_top"))
    si = next(i for i, (a, b) in enumerate(zip(top, h1)) if (a, b) == ("set", "subset"))
    cols = sorted([(0, "id"), (gi, "genre"), (si, "subset")])          # pandas returns columns in file order
    df = pd.read_csv(cache, header=None, skiprows=3, usecols=[c for c, _ in cols], names=[n for _, n in cols],
                     low_memory=False)
    return {int(r.id): (str(r.genre) if str(r.genre) != "nan" else "unknown", str(r.subset))
            for r in df.itertuples() if str(r.id).isdigit()}


def probe():
    ann = download(ANN_URL, DEST / "_cache" / "fmakv2.csv")
    cols, idc, key_cols, mode_cols, rows, out = read_annotations(ann)
    print(f"\nannotation file: {len(rows)} rows, columns {cols}")
    print(f"  id column: {idc!r}; key columns: {key_cols}; mode columns: {mode_cols}")
    print(f"  first rows: {rows[:3]}")
    n_major = sum(o["mode"] == "major" for o in out)
    print(f"  parsed {len(out)} usable rows: {n_major} major, {len(out) - n_major} minor")
    for o in out[:3]:
        print(f"  e.g. id {o['id']:06d} -> {PC_NAMES[o['pc']]} {o['mode']}  (compare with the raw row above)")
    print("\nchecking the audio server ...")
    req = urllib.request.Request(LARGE_URL, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"  fma_large.zip: {int(r.headers.get('Content-Length', 0)) / 1e9:.1f} GB, "
                  f"Accept-Ranges: {r.headers.get('Accept-Ranges')}")
    except Exception as e:                                                      # noqa: BLE001
        print(f"  could not reach {LARGE_URL}: {e}")
    try:
        g = load_genres()
        have = [o for o in out if o["id"] in g and g[o["id"]][1] in ("small", "medium", "large")]
        print(f"\n{len(have)} of {len(out)} annotated tracks have a 30 s clip in fma_large (the rest are only in fma_full)")
        from collections import Counter
        print("  genres:", dict(Counter(g[o['id']][0] for o in have).most_common()))
    except Exception as e:                                                      # noqa: BLE001
        print(f"\ncould not read FMA metadata: {e}")
    print("\nconverter:", "ffmpeg" if shutil.which("ffmpeg") else "afconvert" if shutil.which("afconvert") else "NONE FOUND")


_local = threading.local()


def worker(item, keep_mp3):
    from remotezip import RemoteZip
    tid = item["id"]
    rel = f"audio/{item['genre']}/{tid:06d}.wav"
    wav = DEST / rel
    if wav.exists() and wav.stat().st_size > 1000:
        return item, rel, "skipped"
    if not hasattr(_local, "z"):
        _local.z = RemoteZip(LARGE_URL)
    z = _local.z
    member = f"fma_large/{tid // 1000:03d}/{tid:06d}.mp3"      # folder = first three digits of the 6-digit id
    wav.parent.mkdir(parents=True, exist_ok=True)
    mp3 = wav.with_suffix(".mp3")
    mp3.write_bytes(z.read(member))
    if shutil.which("ffmpeg"):
        cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(mp3), "-ac", "1", "-ar", "22050",
               "-sample_fmt", "s16", str(wav)]
    else:
        cmd = ["afconvert", "-f", "WAVE", "-d", "LEI16@22050", "-c", "1", str(mp3), str(wav)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if not keep_mp3:
        mp3.unlink(missing_ok=True)
    if r.returncode or not wav.exists():
        return item, rel, f"convert failed: {r.stderr.strip()[:120]}"
    return item, rel, "ok"


def fetch(limit, workers, keep_mp3):
    ann = download(ANN_URL, DEST / "_cache" / "fmakv2.csv")
    *_, out = read_annotations(ann)
    g = load_genres()
    todo = []
    for o in out:
        if o["id"] in g and g[o["id"]][1] in ("small", "medium", "large"):
            todo.append({**o, "genre": g[o["id"]][0].replace("/", "-").replace(" ", "_")})
    if limit:
        todo = todo[:limit]
    print(f"{len(todo)} tracks to fetch into {DEST}")
    done, failed = [], []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(worker, it, keep_mp3) for it in todo]
        for n, f in enumerate(as_completed(futs), 1):
            try:
                item, rel, status = f.result()
            except Exception as e:                                              # noqa: BLE001
                failed.append(str(e)[:150])
                continue
            (done if status in ("ok", "skipped") else failed).append((item, rel, status))
            if n % 50 == 0 or n == len(todo):
                print(f"  {n}/{len(todo)}  ({len(failed)} problems)")
    man = DEST / "manifest.csv"
    with open(man, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["wav", "genre", "lerch_label", "key", "tonic", "mode", "source", "visal_relmajor_pc",
                    "lerch_relmajor_pc", "agree", "fma_id"])
        for item, rel, _ in sorted(done, key=lambda t: t[1]):
            name = PC_NAMES[item["pc"]]
            w.writerow([rel, item["genre"], "", f"{name} {item['mode']}", name, item["mode"], "fmak", "", "", "", item["id"]])
    print(f"\nmanifest with {len(done)} tracks -> {man}")
    if failed:
        print(f"{len(failed)} problems, first few:")
        for x in failed[:5]:
            print("  ", x)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe")
    p = sub.add_parser("fetch")
    p.add_argument("--limit", type=int, help="only the first N tracks (try 20 first)")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--keep-mp3", action="store_true")
    a = ap.parse_args()
    DEST.mkdir(parents=True, exist_ok=True)
    if a.cmd == "probe":
        probe()
    else:
        fetch(a.limit, a.workers, a.keep_mp3)


if __name__ == "__main__":
    main()
