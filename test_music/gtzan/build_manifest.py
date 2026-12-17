#!/usr/bin/env python3
# @Author: Andreas Paepcke
# @Date: 2026-12-16
# @File: build_manifest.py
# @Last Modified by: Andreas Paepcke
# @Last Modified time: 2026-12-16 20:44:21
"""
Build manifest.csv for GTZAN: one row per track, pairing the wav file with the
Lerch key label (0-11 major A..G#, 12-23 minor a..g#, -1 modulation/unknown).
Run from the project root: python test_music/gtzan/build_manifest.py
"""
import csv
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PITCH = ['A', 'A#', 'B', 'C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#']

def decode(label):
    if label < 0:
        return '', '', ''
    tonic = PITCH[label % 12]
    mode = 'major' if label < 12 else 'minor'
    return f'{tonic} {mode}', tonic, mode

GENRES = ['blues', 'classical', 'country', 'disco', 'hiphop', 'jazz', 'metal', 'pop', 'reggae', 'rock']
# VISAL (Li & Chan): groundkeys.txt, 1000 lines in genre order; C=0..B=11, relative-MAJOR
# pitch class (a minor key is labeled as its relative major, e.g. A minor -> C -> 0).
visal = [int(x) for x in (ROOT / 'keys_visal' / 'GTZAN-keys' / 'groundkeys.txt').read_text().split()]

def lerch_relmajor_pc(label):
    """Lerch label -> relative-major pitch class with C=0, or None if unknown."""
    if label is None or label < 0:
        return None
    pc = (label % 12 + 9) % 12          # Lerch counts from A; shift to C=0
    return (pc + 3) % 12 if label >= 12 else pc

rows = []
for wav in sorted((ROOT / 'audio').glob('*/*.wav')):
    genre = wav.parent.name
    key_file = ROOT / 'keys_lerch' / genre / f'{wav.stem}.lerch.txt'
    label = int(key_file.read_text().strip()) if key_file.exists() else None
    key, tonic, mode = decode(label) if label is not None else ('', '', '')
    rows.append({
        'wav': str(wav.relative_to(ROOT)), 'genre': genre,
        'lerch_label': '' if label is None else label,
        'key': key, 'tonic': tonic, 'mode': mode, 'source': 'lerch',
    })
    v = visal[GENRES.index(genre) * 100 + int(wav.stem.split('.')[1])]
    lp = lerch_relmajor_pc(label)
    rows[-1].update({'visal_relmajor_pc': v,
                     'lerch_relmajor_pc': '' if lp is None else lp,
                     'agree': '' if lp is None else int(lp == v)})

with open(ROOT / 'manifest.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)

labeled = [r for r in rows if r['key']]
print(f'{len(rows)} tracks, {len(labeled)} with a definite key, '
      f'{len(rows) - len(labeled)} unknown/modulating or missing')

agree = Counter(r['agree'] for r in rows)
print(f"Lerch vs VISAL (relative-major pitch class): agree={agree[1]}, disagree={agree[0]}, "
      f"not comparable={agree['']}")
