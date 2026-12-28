#!/usr/bin/env python3
"""Build the numbers of the Musikey web page (web/musikey/index.html) from the test results.

Run from the repository root with the conda env active:

    python tools/build_web.py                 # writes web/musikey/results.json and tools/data/web_table.html (the table only)
    python tools/build_web.py --splice-table  # also replaces the performance table inside the existing index.html
    python tools/build_web.py --page          # writes a complete NEW index.html: this overwrites hand edits of the prose!

index.html is now edited by hand; only its performance table (the first table in the file) comes from this script.
The page is one static HTML file with inline CSS and no scripts, so it can be copied to any web server.
Numbers come from held-out test clips only (clips the model never trained on):
  * Four conditions on the SAME sampled clips (the T4 plan, tools/data/watch_plan.csv):
      "File"            : the clean-file analysis of those clips (columns offline_* of tools/data/watch_results.csv),
      "Phone recording" : an iPhone recording of the speaker playback, analysed offline (tools/data/phone_recording/phone_results.csv),
      "Phone app"       : the live iPhone app (columns live_* of tools/data/iphone_results.csv, from tools/watch_batch.py --platform iphone),
      "Watch"           : the live watch app (columns live_* of tools/data/watch_results.csv, written by tools/watch_batch.py).
    A condition whose data file is missing shows "pending".
  * The larger File-only evaluation (all held-out test clips; tools/data/gtzan_eval.csv, fmak_eval_mlp.csv) is quoted in the text.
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


CONDITIONS = ("File", "Phone recording", "Phone app", "Watch")


def sample_conditions():
    """{condition: [(group, relation, confident)]} on the sampled clips; a missing condition is None."""
    res = read_csv(DATA / "watch_results.csv")
    if not res:
        return {k: None for k in CONDITIONS}
    file_items = [(r["group"], r["offline_relation"], r["offline_confident"] == "1") for r in res]
    watch_items = []
    for r in res:
        if r["live_status"] == "ok":
            watch_items.append((r["group"], r["live_relation"], r["live_confident"] == "1"))
        else:
            watch_items.append((r["group"], "none", False))      # no estimate or no log: no answer
    ph = read_csv(DATA / "phone_recording" / "phone_results.csv")
    phone_items = [(r["group"], r["0_20_relation"] or "none", r["0_20_confident"] == "1") for r in ph] if ph else None
    ip = read_csv(DATA / "iphone_results.csv")
    app_items = [(r["group"], r["live_relation"] if r["live_status"] == "ok" else "none", r["live_confident"] == "1")
                 for r in ip] if ip else None
    return {"File": file_items, "Phone recording": phone_items, "Phone app": app_items, "Watch": watch_items}


def display_percents(counts, n):
    """Whole-number percentages of the six outcome groups that add up to exactly 100.

    Exact is rounded normally (it is the headline number). The other five share what is left (100 - exact) by
    largest-remainder rounding. The summary columns (same notes, same tonic, fifth neighbor) are then sums of the
    DISPLAYED parts, so every row of the table adds up. A displayed value can differ from plain rounding by one point."""
    if n == 0:
        return {k: None for k in counts}
    true = {k: 100.0 * v / n for k, v in counts.items()}
    out = {"exact": int(true["exact"] + 0.5)}
    rest = [k for k in counts if k != "exact"]
    for k in rest:
        out[k] = int(true[k])
    left = (100 - out["exact"]) - sum(out[k] for k in rest)
    for k in sorted(rest, key=lambda k: -(true[k] - out[k]))[:left]:
        out[k] += 1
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
    d = display_percents({k: c[k] for k in CATS + ["none"]}, n)
    return {"n": n, **c, "disp": d, "confident": conf, "exact_when_confident": right_conf,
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
    return (f'<span title="95% interval {100 * lo:.0f}–{100 * hi:.0f}%">{t["disp"]["exact"]}%</span>'
            f'<small>{100 * lo:.0f}–{100 * hi:.0f}</small>')


CLASS = {"File": "", "Phone recording": "mid", "Phone app": "alt2", "Watch": "alt"}
TIP = {"File": "analysis of the clean file", "Phone recording": "iPhone recording of the speaker, analysed afterwards",
       "Phone app": "the iPhone app, listening live", "Watch": "the watch app, listening live"}


def row_html(genre, cond, t, first, span):
    g_cell = f'<th rowspan="{span}" scope="rowgroup">{html.escape(genre)}</th>' if first else ""
    c_cell = f'<td class="cond" title="{TIP[cond]}">{cond}</td>'
    if t is None:
        return f'<tr class="{CLASS[cond]}">{g_cell}{c_cell}<td colspan="13" class="pending">pending</td></tr>'
    n = t["n"]
    few = ' class="few"' if n < FEW else ""
    d = t["disp"]
    cells = [f'<td{few}>{n}</td>', f'<td class="num ex">{exact_cell(t)}</td>']
    cells += [f'<td class="num">{d[k]}%</td>' for k in ("fifth", "relative", "parallel", "other", "none")]
    cells += [f'<td class="num sum">{d["exact"] + d[k]}%</td>' for k in ("relative", "parallel", "fifth")]
    cells += [f'<td class="num">{pct(t["confident"], n)}</td>', f'<td class="num">{pct(t["exact_when_confident"], t["confident"])}</td>']
    cells += [f'<td class="num">{t["mirex"]:.2f}</td>']
    return f'<tr class="{CLASS[cond]}">{g_cell}{c_cell}{"".join(cells)}</tr>'


HEAD = """<thead>
<tr class="grp"><th rowspan="2">Genre</th><th rowspan="2">Condition</th><th rowspan="2">Clips</th>
<th colspan="6">What the app said (each clip counted once)</th>
<th colspan="3">Practical summaries</th><th colspan="2">When sure</th><th rowspan="2" title="MIREX score: exact 1, fifth 0.5, relative 0.3, parallel 0.2">Score</th></tr>
<tr><th>Exact</th><th>Fifth</th><th>Relative</th><th>Parallel</th><th>Other</th><th>No answer</th>
<th title="exact + relative">Same notes</th><th title="exact + parallel">Same tonic</th><th title="exact + fifth">Fifth neighbor</th>
<th>Sure</th><th>Right</th></tr>
</thead>"""


def table_html(rows):
    """rows: {condition: {genre: tally} or None}"""
    ref = rows["File"]
    genres = sorted((g for g in ref if g != "all genres"), key=lambda g: -ref[g]["n"])
    body = []
    for gname in ["all genres"] + genres:
        for i, cond in enumerate(CONDITIONS):
            body.append(row_html(gname, cond, rows[cond].get(gname) if rows[cond] else None, i == 0, len(CONDITIONS)))
    return f'<div class="scroll"><table>{HEAD}<tbody>{"".join(body)}</tbody></table></div>'


CSS = """
:root{--ink:#1b1a3a;--muted:#5d5c7e;--line:#dcdaf0;--accent:#5b4fd0;--bg:#f6f5fc;--tint:#ecebf8;--night:#0b0629;--navy:#1e2e61;--glow:#8479c3}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.hero{color:#fff;background:radial-gradient(circle at 12% 35%,rgba(132,121,195,.42),transparent 46%),radial-gradient(circle at 88% 120%,rgba(87,140,230,.30),transparent 50%),linear-gradient(135deg,var(--night) 0%,#14123f 55%,var(--navy) 100%)}
.hero .in{max-width:76rem;margin:0 auto;padding:2.2rem 1.25rem 2.4rem;display:flex;gap:1.6rem;align-items:center}
.hero img.logo{border-radius:22px;flex:none;box-shadow:0 0 38px rgba(132,121,195,.55)}
.hero h1{font-size:2.6rem;line-height:1.1;margin:0 0 .35rem;letter-spacing:-.02em;color:#fff}
.hero .lede{font-size:1.15rem;color:#d3d3ee;max-width:42rem;margin:0}
.status{display:inline-block;margin:.9rem 0 0;padding:.2rem .7rem;border:1px solid rgba(255,255,255,.3);border-radius:99px;font-size:.85rem;color:#d3d3ee;background:rgba(255,255,255,.08)}
main{max-width:76rem;margin:0 auto;padding:1.2rem 1.25rem 4rem}
h2{font-size:1.4rem;margin:2.4rem 0 .6rem;letter-spacing:-.01em;color:#201c5a;padding-bottom:.25rem;border-bottom:2px solid var(--tint)}
a{color:var(--accent)}
dl.outcomes{display:grid;grid-template-columns:max-content 1fr;gap:.35rem 1.2rem;margin:1rem 0;padding:1rem 1.2rem;background:var(--tint);border-radius:10px;border-left:4px solid var(--glow)}
dl.outcomes dt{font-weight:600}dl.outcomes dd{margin:0;color:var(--ink)}
ol.exp{padding-left:1.3rem}ol.exp li{margin:.7rem 0}ol.exp li::marker{color:var(--accent);font-weight:700}
.scroll{overflow-x:auto;margin:1.2rem 0;border:1px solid var(--line);border-radius:10px;background:#fff;clear:both}
table{border-collapse:collapse;width:100%;font-size:.88rem;font-variant-numeric:tabular-nums}
th,td{padding:.42rem .5rem;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
thead th{background:var(--tint);font-weight:600;text-align:center;border-bottom:1px solid var(--line)}
tbody th{text-align:left;font-weight:600;background:#fff;vertical-align:top;text-transform:capitalize;border-right:1px solid var(--line)}
td.cond{text-align:left;color:var(--muted)}
td.num small{display:block;font-size:.68rem;color:var(--muted)}
td.sum{background:#f7f6fd}td.few{color:#b45309}
tr.mid td{background:#fbfaff}tr.mid td.sum{background:#f3f1fc}
tr.alt td{background:#f4f2fd}tr.alt td.sum{background:#ece9fa}
tr.alt td.cond,tr.alt td.ex{color:#2a1f8f;font-weight:600}
tr.alt2 td{background:#f0eefb}tr.alt2 td.sum{background:#e8e5f8}
tr.alt2 td.cond,tr.alt2 td.ex{color:#2a1f8f;font-weight:600}
td.pending{text-align:center;color:var(--muted);font-style:italic}
.notes li{margin:.4rem 0}
figure.side{float:right;width:19rem;margin:.3rem 0 1rem 1.6rem}
figure{margin:0}figure img{width:100%;height:auto;border-radius:10px;border:1px solid var(--line);box-shadow:0 4px 18px rgba(32,28,90,.14)}
figcaption{font-size:.82rem;color:var(--muted);margin-top:.4rem}
@media (max-width:700px){figure.side{float:none;width:100%;margin:1rem 0}.hero .in{flex-direction:column;align-items:flex-start}}
footer{margin-top:3rem;color:var(--muted);font-size:.85rem;clear:both}
code{font-size:.9em;background:var(--tint);padding:.05rem .3rem;border-radius:4px}
"""


def page(rows, full, generated, counts_line, src):
    f, ph, w = (rows[k]["all genres"] if rows[k] else None for k in ("File", "Phone recording", "Watch"))
    n = f["n"]
    summary = (f"Across all genres, the file analysis finds the exact key for <b>{f['disp']['exact']}%</b> of the {n} clips, "
               f"the phone recording for <b>{ph['disp']['exact']}%</b> and the watch for <b>{w['disp']['exact']}%</b>. "
               f"On the score, which also gives credit for near misses, that is <b>{f['mirex']:.2f}</b>, <b>{ph['mirex']:.2f}</b> and "
               f"<b>{w['mirex']:.2f}</b>. In this setup most of the drop happens between the phone and the watch rather than between the file and the phone: "
               f"a good microphone in the same spot recovers a large part of what the watch loses. The watch gave no answer at all for "
               f"{w['disp']['none']}% of the clips, because everything it heard in those twenty seconds was below the quietest sound it analyses. "
               f"When the watch says it is sure, it is exactly right {pct(w['exact_when_confident'], w['confident'])} of the time "
               f"(the file analysis: {pct(f['exact_when_confident'], f['confident'])}).") if (f and ph and w) else \
              "Some of the experiments are still pending."
    all_t = full["all genres"]
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Musikey: the key of the music you are hearing</title>
<style>{CSS}</style></head>
<body>
<header class="hero"><div class="in">
<img class="logo" src="logo.png" width="96" height="96" alt="Musikey logo: a glowing key">
<div><h1>Musikey</h1>
<p class="lede">An Apple Watch app that listens to music for about twenty seconds and tells you its key,
for example “G major” or “F♯ minor”, with a plain “unsure” when it cannot tell.</p>
<span class="status">In development · figures updated {generated}</span></div>
</div></header>
<main>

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
<dt>No answer</dt><dd>The app could not hear enough music to say anything.</dd>
</dl>
<p>Three summaries add these groups up in ways that matter in practice. <b>Same notes</b> is exact plus relative: you would
play the same scale. <b>Same tonic</b> is exact plus parallel: the home note is right and only major or minor is in doubt.
<b>Fifth neighbor</b> is exact plus fifth. <b>Sure</b> is how often the app commits to an answer instead of showing “unsure”,
and <b>Right</b> is how often that committed answer is exact. <b>Score</b> is the standard research score (MIREX): exact 1,
fifth 0.5, relative 0.3, parallel 0.2, other 0.</p>

<h2>How we tested</h2>
<figure class="side"><img src="test-setup.jpg" alt="An Apple Watch on a tripod, charging, next to a laptop whose speakers play the test clips">
<figcaption>The watch experiment: the watch on a tripod, 50 cm from the point where the laptop's display and keyboard meet.
The laptop plays one clip after another and starts the app on the watch for each.</figcaption></figure>
<p>We ran the same songs through three experiments. Each one answers a different question.</p>
<ol class="exp">
<li><b>File.</b> <i>How good is the method itself?</i> The app's analysis is run on the first twenty seconds of a clean digital
copy of the song. There is no speaker, no microphone and no room, so this is the best the method can do.</li>
<li><b>Phone.</b> <i>What does it cost to play music through a speaker and pick it up in a room?</i> A laptop plays the song,
an iPhone records it from 50 cm away, and afterwards we run the same analysis on that recording. There is no iPhone app yet;
the phone stands in as a good microphone.</li>
<li><b>Watch.</b> <i>What do you get in real use?</i> The same laptop plays the song while a real Apple Watch SE sits on a tripod
50 cm away. For every song the laptop starts Musikey on the watch, which listens for twenty seconds with its own
microphone and shows its answer.</li>
</ol>
<p>All three experiments use the same {n} songs: {src["gtzan"]} clips from the <a href="https://github.com/alexanderlerch/gtzan_key">GTZAN-Key</a> collection and {src["fmak"]} from
<a href="https://zenodo.org/records/12759100">FMAKv2</a>, up to forty per genre. The songs are <i>held out</i>: the app never saw them while it was being trained.
In the speaker experiments every clip was played at the same, moderate loudness (a little softer than typical streamed
music), one clip every 35 seconds for about three and a half hours. The Watch run took place on December 23, 2026, the Phone run
on December 25.</p>

<h2>How well does it work?</h2>
<p>Every genre has three rows, one for each experiment and always for the same clips, so reading down a block shows what each
step costs. Percentages in the “Exact” column carry a 95% interval underneath, because small groups are noisy. Orange clip
counts mean fewer than {FEW} clips, so read those rows as a hint, not a measurement.</p>
{table_html(rows)}
<p>{summary}</p>
<p>For comparison, the file analysis on <i>all</i> {all_t["n"]} held-out test clips (a larger set than the three experiments used)
finds the exact key for {all_t["disp"]["exact"]}% and the same notes for {all_t["disp"]["exact"] + all_t["disp"]["relative"]}%.</p>

<h2>Things to know</h2>
<ul class="notes">
<li><b>Home key, not the key right now.</b> A piece that modulates can sit in another key for a stretch. The app reports the
key of the twenty seconds it heard, and the references here are each song's overall key.</li>
<li><b>Labels are human judgments.</b> The reference keys come from two public collections (GTZAN-Key and FMAKv2), each
annotated by a small number of people. Some labels are debatable, which puts a ceiling on any measured accuracy.</li>
<li><b>Genre labels are coarse.</b> FMAKv2 has genre information for only part of its tracks; the rest appear as “unknown genre”.
Genres with few clips are marked in orange.</li>
<li><b>Songs by the same artist.</b> Many clips come from the same artists, so they are not fully independent measurements, and the
intervals are somewhat too narrow, most for genres with a few prolific artists.</li>
<li><b>One speaker, one room, one level.</b> All speaker results come from a laptop's speakers in one room at one loudness.
A quiet recording or a watch several metres from the speaker gives “no answer” or an unreliable one.</li>
<li><b>The phone rows are an analysis, not an app.</b> The recording was analysed afterwards on a computer, so an iPhone app
may do better or worse than shown.</li>
</ul>

<footer>Held-out test clips: {counts_line}. Generated by <code>tools/build_web.py</code>. Data and method are in the project repository.</footer>
</main></body></html>
"""


def splice_table(table):
    """Replace the first <div class="scroll"><table>...</table></div> of index.html (the performance table)."""
    path = OUT / "index.html"
    text = path.read_text(encoding="utf-8")
    start = text.index('<div class="scroll"><table>')
    end = text.index("</table></div>", start) + len("</table></div>")
    path.write_text(text[:start] + table + text[end:], encoding="utf-8")


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--page", action="store_true", help="write a complete new index.html (overwrites hand edits)")
    ap.add_argument("--splice-table", action="store_true", help="replace the performance table inside the existing index.html")
    args = ap.parse_args()
    off = offline_clips()
    if not off:
        raise SystemExit("No offline evaluation data found in tools/data.")
    full = rows_for(off)
    cond = sample_conditions()
    if cond["File"] is None:
        raise SystemExit("tools/data/watch_results.csv is missing: no sampled clips.")
    rows = {k: (rows_for(v) if v else None) for k, v in cond.items()}
    res = read_csv(DATA / "watch_results.csv")
    src = {"gtzan": sum(r["source"] == "gtzan" for r in res), "fmak": sum(r["source"] == "fmak" for r in res)}
    generated = dt.date.today().strftime("%B %-d, %Y")
    counts_line = f"{full['all genres']['n']} for the file-only evaluation, {len(res)} for the three experiments"
    OUT.mkdir(parents=True, exist_ok=True)
    table = table_html(rows)
    (DATA / "web_table.html").write_text(table, encoding="utf-8")
    if args.page:
        (OUT / "index.html").write_text(page(rows, full, generated, counts_line, src), encoding="utf-8")
    if args.splice_table:
        splice_table(table)
    (OUT / "results.json").write_text(json.dumps({"generated": generated, "file_all_test_clips": full, **{k.lower(): v for k, v in rows.items()}},
                                                 indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", OUT / "results.json", DATA / "web_table.html",
          *(["and a new index.html"] if args.page else []), *(["; table spliced into index.html"] if args.splice_table else []))
    for k in CONDITIONS:
        t = rows[k]["all genres"] if rows[k] else None
        if t:
            print(f"  {k:6s} n={t['n']} exact {t['exact'] / t['n']:.1%} MIREX {t['mirex']:.3f}")


if __name__ == "__main__":
    main()
