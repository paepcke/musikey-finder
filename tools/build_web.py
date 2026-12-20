#!/usr/bin/env python3
"""Build the Musikey web page (web/musikey/index.html) and its data (web/musikey/results.json).

Run from the repository root with the conda env active:

    python tools/build_web.py

The page is one static HTML file with inline CSS and no scripts, so it can be copied to any web server.
Numbers come from held-out test clips only (clips the model never trained on):
  * "File": tools/data/gtzan_eval.csv and tools/data/fmak_eval_mlp.csv, restricted to the GTZAN and FMAK test splits.
  * "Watch": tools/data/watch_results.csv, written by tools/watch_batch.py. Until that exists, the watch rows say "pending".
"""
import csv
import datetime as dt
import html
import json
import math
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "tools" / "data"
OUT = REPO / "web" / "musikey"
CATS = ["exact", "fifth", "relative", "parallel", "other"]
MIREX = {"exact": 1.0, "fifth": 0.5, "relative": 0.3, "parallel": 0.2, "other": 0.0, "none": 0.0}
FEW = 20          # rows with fewer clips than this are flagged


def read_csv(path):
    if not Path(path).exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def canon(genre):
    gl = genre.strip().lower().replace("hiphop", "hip-hop")
    return "unknown genre" if gl == "unknown" else gl


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def offline_clips():
    """[(group, relation, confident)] for the held-out test clips, file analysis."""
    out = []
    gs = {r["wav"]: r for r in read_csv(DATA / "gtzan_splits.csv")}
    for r in read_csv(DATA / "gtzan_eval.csv"):
        s = gs.get(r["wav"])
        if s and s["split"] == "test" and r["labels_agree"] == "1" and r["reference"] and r["relation"] in MIREX:
            out.append((canon(r["genre"]), r["relation"], r["confident"] == "1"))
    fs = {r["fma_id"]: r for r in read_csv(DATA / "fmak_splits.csv")}
    for r in read_csv(DATA / "fmak_eval_mlp.csv"):
        s = fs.get(r["fma_id"])
        if s and s["split"] == "test" and r["relation"] in MIREX:
            out.append((canon(r["genre"]), r["relation"], r["confident"] == "1"))
    return out


def watch_clips():
    out = []
    for r in read_csv(DATA / "watch_results.csv"):
        if r["live_status"] == "ok":
            out.append((r["group"], r["live_relation"], r["live_confident"] == "1"))
        else:
            out.append((r["group"], "none", False))      # no estimate or no log: no answer
    return out


def tally(items):
    n = len(items)
    c = {k: 0 for k in CATS + ["none"]}
    conf = right_conf = 0
    for _, rel, confident in items:
        c[rel] += 1
        if confident:
            conf += 1
            right_conf += rel == "exact"
    lo, hi = wilson(c["exact"], n)
    return {"n": n, **c, "confident": conf, "exact_when_confident": right_conf,
            "same_notes": c["exact"] + c["relative"], "same_tonic": c["exact"] + c["parallel"],
            "fifth_neighbor": c["exact"] + c["fifth"], "exact_lo": lo, "exact_hi": hi,
            "mirex": sum(MIREX[k] * c[k] for k in c) / n if n else 0.0}


def rows_for(items):
    groups = defaultdict(list)
    for it in items:
        groups[it[0]].append(it)
        groups["all genres"].append(it)
    return {k: tally(v) for k, v in groups.items()}


def pct(k, n):
    return "–" if n == 0 else f"{100 * k / n:.0f}%"


def exact_cell(t):
    lo, hi = t["exact_lo"], t["exact_hi"]
    return (f'<span title="95% interval {100 * lo:.0f}–{100 * hi:.0f}%">{pct(t["exact"], t["n"])}</span>'
            f'<small>{100 * lo:.0f}–{100 * hi:.0f}</small>')


def row_html(genre, cond, t, first, span):
    g_cell = f'<th rowspan="{span}" scope="rowgroup">{html.escape(genre)}</th>' if first else ""
    if t is None:
        return (f'<tr class="{ "alt" if cond == "Watch" else "" }">{g_cell}<td class="cond">{cond}</td>'
                f'<td colspan="13" class="pending">pending</td></tr>')
    n = t["n"]
    few = ' class="few"' if n < FEW else ""
    cells = [f'<td{few}>{n}</td>', f'<td class="num ex">{exact_cell(t)}</td>']
    cells += [f'<td class="num">{pct(t[k], n)}</td>' for k in ("fifth", "relative", "parallel", "other", "none")]
    cells += [f'<td class="num sum">{pct(t[k], n)}</td>' for k in ("same_notes", "same_tonic", "fifth_neighbor")]
    cells += [f'<td class="num">{pct(t["confident"], n)}</td>', f'<td class="num">{pct(t["exact_when_confident"], t["confident"])}</td>']
    cells += [f'<td class="num">{t["mirex"]:.2f}</td>']
    return f'<tr class="{ "alt" if cond == "Watch" else "" }">{g_cell}<td class="cond">{cond}</td>{"".join(cells)}</tr>'


HEAD = """<thead>
<tr class="grp"><th rowspan="2">Genre</th><th rowspan="2">Condition</th><th rowspan="2">Clips</th>
<th colspan="6">What the app said (each clip counted once)</th>
<th colspan="3">Practical summaries</th><th colspan="2">When sure</th><th rowspan="2" title="MIREX score: exact 1, fifth 0.5, relative 0.3, parallel 0.2">Score</th></tr>
<tr><th>Exact</th><th>Fifth</th><th>Relative</th><th>Parallel</th><th>Other</th><th>No answer</th>
<th title="exact + relative">Same notes</th><th title="exact + parallel">Same tonic</th><th title="exact + fifth">Fifth neighbor</th>
<th>Sure</th><th>Right</th></tr>
</thead>"""


def table_html(file_rows, watch_rows):
    genres = sorted((g for g in file_rows if g != "all genres"), key=lambda g: -file_rows[g]["n"])
    order = ["all genres"] + genres
    body = []
    for gname in order:
        body.append(row_html(gname, "File", file_rows.get(gname), True, 2))
        body.append(row_html(gname, "Watch", watch_rows.get(gname) if watch_rows else None, False, 2))
    return f'<div class="scroll"><table>{HEAD}<tbody>{"".join(body)}</tbody></table></div>'


CSS = """
:root{--ink:#1d2433;--muted:#5b6475;--line:#dfe3ea;--accent:#2f5fd0;--bg:#fbfbfd;--tint:#f1f4fa}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:76rem;margin:0 auto;padding:2.5rem 1.25rem 4rem}
h1{font-size:2.4rem;line-height:1.15;margin:0 0 .4rem;letter-spacing:-.02em}
h2{font-size:1.4rem;margin:2.6rem 0 .6rem;letter-spacing:-.01em}
.lede{font-size:1.2rem;color:var(--muted);max-width:42rem}
.status{display:inline-block;margin:.9rem 0 0;padding:.2rem .7rem;border:1px solid var(--line);border-radius:99px;font-size:.85rem;color:var(--muted);background:#fff}
dl.outcomes{display:grid;grid-template-columns:max-content 1fr;gap:.35rem 1.2rem;margin:1rem 0;padding:1rem 1.2rem;background:var(--tint);border-radius:10px}
dl.outcomes dt{font-weight:600}dl.outcomes dd{margin:0;color:var(--ink)}
.scroll{overflow-x:auto;margin:1.2rem 0;border:1px solid var(--line);border-radius:10px;background:#fff}
table{border-collapse:collapse;width:100%;font-size:.88rem;font-variant-numeric:tabular-nums}
th,td{padding:.42rem .5rem;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
thead th{background:var(--tint);font-weight:600;text-align:center;border-bottom:1px solid var(--line)}
tbody th{text-align:left;font-weight:600;background:#fff;vertical-align:top;text-transform:capitalize}
td.cond{text-align:left;color:var(--muted)}
td.num small{display:block;font-size:.68rem;color:var(--muted)}
td.sum{background:#f7f9fd}td.few{color:#b45309}
tr.alt td{background:#fcfcfe}tr.alt td.sum{background:#f4f7fc}
td.pending{text-align:center;color:var(--muted);font-style:italic}
.notes li{margin:.4rem 0}
img.logo{border-radius:22px;display:block;margin-bottom:1rem}
figure{margin:1.2rem 0}figure img{max-width:100%;height:auto;border-radius:10px;border:1px solid var(--line)}figcaption{font-size:.85rem;color:var(--muted);margin-top:.4rem}
footer{margin-top:3rem;color:var(--muted);font-size:.85rem}
code{font-size:.9em;background:var(--tint);padding:.05rem .3rem;border-radius:4px}
"""


def page(file_rows, watch_rows, generated, n_watch, counts):
    all_f = file_rows["all genres"]
    watch_note = (f"The watch rows summarize {n_watch} clips played through a speaker and heard by the watch's own microphone."
                  if watch_rows else
                  "The watch rows are filled in from an overnight run on a real Apple Watch and are still pending.")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Musikey: the key of the music you are hearing</title>
<style>{CSS}</style></head>
<body><main>
<img class="logo" src="logo.png" width="96" height="96" alt="Musikey logo: a glowing key">
<h1>Musikey</h1>
<p class="lede">An Apple Watch app that listens to music for about twenty seconds and tells you its key,
for example “G major” or “F♯ minor”, with a plain “unsure” when it cannot tell.</p>
<span class="status">In development · figures updated {generated}</span>

<h2>What “right” means</h2>
<p>A song has one home key: a tonic note and a mode, major or minor. Many keys are close relatives of each other,
and musicians care about the difference between a near miss and a real miss. The table sorts every answer into one of
these groups, shown here for a song whose true key is <b>G major</b>:</p>
<dl class="outcomes">
<dt>Exact</dt><dd>G major. Right tonic, right mode.</dd>
<dt>Fifth</dt><dd>D major or C major. The same mode, a perfect fifth up or down, so the scales differ by a single note.</dd>
<dt>Relative</dt><dd>E minor. The minor key that uses the same seven notes as G major.</dd>
<dt>Parallel</dt><dd>G minor. The same tonic, but the wrong mode.</dd>
<dt>Other</dt><dd>Any other key.</dd>
<dt>No answer</dt><dd>The app could not hear enough music to say anything (watch rows only).</dd>
</dl>
<p>Three summaries add these groups up in ways that matter in practice. <b>Same notes</b> is exact plus relative: you would
play the same scale. <b>Same tonic</b> is exact plus parallel: the home note is right and only major or minor is in doubt.
<b>Fifth neighbor</b> is exact plus fifth. <b>Sure</b> is how often the app commits to an answer instead of showing “unsure”,
and <b>Right</b> is how often that committed answer is exact. <b>Score</b> is the standard research score (MIREX): exact 1,
fifth 0.5, relative 0.3, parallel 0.2, other 0.</p>

<h2>How well does it work?</h2>
<p><b>File</b> rows analyse the first 20 seconds of a clean recording. <b>Watch</b> rows play the clip through a speaker
at the same loudness as typical streamed music, 50 cm from the watch, and use the watch's microphone. {watch_note}
All clips are <i>held out</i>: the app never saw them while it was being trained. Percentages in the “Exact” column carry a
95% interval underneath, because small groups are noisy. Orange clip counts mean fewer than {FEW} clips, so read those
rows as a hint, not a measurement.</p>
<figure><img src="test-setup.jpg" alt="An Apple Watch on a tripod, charging, next to a laptop whose speakers play the test clips">
<figcaption>The watch test setup: the watch on a tripod, 50 cm from the point where the laptop's display and keyboard meet.
The laptop plays one clip after another and starts the app on the watch for each.</figcaption></figure>
{table_html(file_rows, watch_rows)}
<p>Across all genres the file analysis gets the exact key for <b>{pct(all_f["exact"], all_f["n"])}</b> of {all_f["n"]} clips,
the same notes (exact or relative) for <b>{pct(all_f["same_notes"], all_f["n"])}</b>, and when it says it is sure it is exactly right
<b>{pct(all_f["exact_when_confident"], all_f["confident"])}</b> of the time.</p>

<h2>Things to know</h2>
<ul class="notes">
<li><b>Home key, not the key right now.</b> A piece that modulates can sit in another key for a stretch. The app reports the
key of the twenty seconds it heard, and the references here are each song's overall key.</li>
<li><b>Labels are human judgments.</b> The reference keys come from two public collections (GTZAN-Key and FMAKv2), each
annotated by a small number of people. Some labels are debatable, which puts a ceiling on any measured accuracy.</li>
<li><b>Genre labels are coarse.</b> FMAKv2 has genre information for only part of its tracks; the rest appear as “unknown genre”.
Genres with few clips are marked in orange.</li>
<li><b>Loudness and distance matter.</b> A quiet recording or a watch several metres from the speaker gives “no answer” or an
unreliable one. Within about half a metre of a normal speaker the watch results above apply.</li>
</ul>

<footer>Held-out test clips: {counts}. Generated by <code>tools/build_web.py</code>. Data and method are in the project repository.</footer>
</main></body></html>
"""


def main():
    off = offline_clips()
    if not off:
        raise SystemExit("No offline evaluation data found in tools/data.")
    file_rows = rows_for(off)
    wc = watch_clips()
    watch_rows = rows_for(wc) if wc else None
    generated = dt.date.today().strftime("%B %-d, %Y")
    counts = f"{file_rows['all genres']['n']} for file analysis" + (f", {len(wc)} for the watch" if wc else "")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.html").write_text(page(file_rows, watch_rows, generated, len(wc), counts), encoding="utf-8")
    (OUT / "results.json").write_text(json.dumps({"generated": generated, "file": file_rows, "watch": watch_rows},
                                                 indent=1, ensure_ascii=False), encoding="utf-8")
    a = file_rows["all genres"]
    print(f"wrote {OUT / 'index.html'}: file n={a['n']} exact {a['exact'] / a['n']:.1%} MIREX {a['mirex']:.3f}"
          f"{'; watch n=' + str(len(wc)) if wc else '; watch rows pending'}")


if __name__ == "__main__":
    main()
