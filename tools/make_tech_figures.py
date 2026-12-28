#!/usr/bin/env python3
"""Draw the model figure of the web page's technical section (an imagined song and example output, not real data).

    python tools/make_tech_figures.py      # writes web/musikey/fig-model.svg

fig-model.svg: the key model as a box: chroma vector in at the bottom, 24 key probabilities out at the top, weights from training.
The spectrogram figure above it on the page (fig-chroma_manual_v2.png) was drawn by hand.
"""
import math
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "web" / "musikey"
FONT = 'font-family="-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,Helvetica,Arial,sans-serif"'
INK, MUTED, ACC, RED, NIGHT = "#1b1a3a", "#5d5c7e", "#5b4fd0", "#e5322d", "#0b0629"
NAMES = ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"]


def lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


STOPS = [(0.0, (11, 6, 41)), (0.35, (60, 50, 150)), (0.65, (132, 121, 195)), (0.85, (150, 190, 255)), (1.0, (255, 245, 255))]


def colour(v):
    v = max(0.0, min(1.0, v))
    for (t0, c0), (t1, c1) in zip(STOPS, STOPS[1:]):
        if v <= t1:
            r, g, b = lerp(c0, c1, (v - t0) / (t1 - t0))
            return f"#{int(r):02x}{int(g):02x}{int(b):02x}"
    return "#ffffff"


def text(x, y, s, size=13, fill=INK, anchor="start", weight="normal", style=""):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}" {style} {FONT}>{s}</text>'


def arrow(x1, y1, x2, y2, colour_=INK, w=2.5, head=9):
    ang = math.atan2(y2 - y1, x2 - x1)
    hx, hy = x2 - head * math.cos(ang), y2 - head * math.sin(ang)
    p1 = (hx + head * 0.55 * math.sin(ang), hy - head * 0.55 * math.cos(ang))
    p2 = (hx - head * 0.55 * math.sin(ang), hy + head * 0.55 * math.cos(ang))
    return (f'<line x1="{x1}" y1="{y1}" x2="{hx:.1f}" y2="{hy:.1f}" stroke="{colour_}" stroke-width="{w}" stroke-linecap="round"/>'
            f'<polygon points="{x2},{y2} {p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}" fill="{colour_}"/>')


def bars(x0, y0, w, h, vals, labels=True, highlight=None, fill=ACC, label_size=11):
    """12 (or n) bars sitting on the baseline y0, tallest = h."""
    n = len(vals)
    bw = w / n
    vmax = max(vals)
    s = [f'<line x1="{x0}" y1="{y0}" x2="{x0 + w}" y2="{y0}" stroke="{MUTED}" stroke-width="1"/>']
    for i, v in enumerate(vals):
        bh = h * v / vmax
        c = RED if highlight == i else fill
        s.append(f'<rect x="{x0 + i * bw + bw * 0.12:.1f}" y="{y0 - bh:.1f}" width="{bw * 0.76:.1f}" height="{bh:.1f}" rx="2" fill="{c}"/>')
        if labels:
            s.append(text(f"{x0 + i * bw + bw / 2:.1f}", y0 + 15, NAMES[i], label_size, RED if highlight == i else MUTED, "middle",
                          "bold" if highlight == i else "normal"))
    return "".join(s)


# ------------------------------------------------------------------------------------------------ helpers (an imagined song, used by the model figure)
def spectrogram_cells():
    """40 columns (0.5 s each) x 36 rows (semitones, MIDI 79 at the top down to 44) for a C - Am - F - G loop."""
    chords = [(0, 4, 7), (9, 0, 4), (5, 9, 0), (7, 11, 2)]           # pitch classes
    rnd = random.Random(7)
    cols, rows = 40, 36
    top = 79
    grid = [[0.0] * cols for _ in range(rows)]
    for c in range(cols):
        chord = chords[(c // 10) % 4]
        for pc in chord:
            for midi in range(44, 80):
                if midi % 12 != pc:
                    continue
                strength = 0.95 - 0.012 * (midi - 44)                 # bass notes are a little stronger
                for k, (dm, wgt) in enumerate(((0, 1.0), (12, 0.45), (19, 0.3), (24, 0.2))):
                    m = midi + dm
                    if 44 <= m <= 79:
                        grid[top - m][c] += strength * wgt
        for r in range(rows):
            grid[r][c] += rnd.random() * 0.12
        # a little decay at the start of each chord: notes ring out
        phase = (c % 10) / 10.0
        for r in range(rows):
            grid[r][c] *= 1.0 - 0.25 * phase
    vmax = max(max(row) for row in grid)
    return [[v / vmax for v in row] for row in grid], cols, rows, top


def chroma_of(grid, rows, top, cols_sel):
    v = [0.0] * 12
    for r in range(rows):
        pc = (top - r) % 12
        for c in cols_sel:
            v[pc] += grid[r][c] ** 1.5
    return v


# ------------------------------------------------------------------------------------------------ figure 2
def figure_model():
    W, H = 980, 800
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="The key model: a 12-bar chroma vector goes into a box that holds a small neural network, whose weights were trained on labeled songs; out comes a probability for each of 24 keys">']
    s.append(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')
    # --- top: output distribution
    keys = ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"]
    probs = [0.0] * 24
    probs[0] = 0.46                    # C major
    probs[12 + 9] = 0.21               # A minor
    probs[7] = 0.06; probs[12 + 4] = 0.05; probs[5] = 0.04; probs[12] = 0.03    # G major, E minor, F major, C minor
    rest = 1 - sum(probs)
    others = [i for i in range(24) if probs[i] == 0]
    for i in others:
        probs[i] = rest / len(others)
    OX, OY, OW, OH = 150, 120, 560, 150
    s.append(text(OX + OW / 2, 34, "What comes out: a probability for each of the 24 keys", 15, INK, "middle", "bold"))
    s.append(text(OX + OW / 2, 54, "(an example)", 12, MUTED, "middle"))
    bw = OW / 24
    s.append(f'<line x1="{OX}" y1="{OY + OH}" x2="{OX + OW}" y2="{OY + OH}" stroke="{MUTED}"/>')
    labelled = {0: "C major", 21: "A minor", 12: "C minor"}
    for i, p in enumerate(probs):
        bh = OH * p / 0.5
        col = RED if i == 0 else ACC
        s.append(f'<rect x="{OX + i * bw + 2:.1f}" y="{OY + OH - bh:.1f}" width="{bw - 4:.1f}" height="{bh:.1f}" rx="2" fill="{col}"/>')
        if i in labelled:
            s.append(text(f"{OX + i * bw + bw / 2:.1f}", f"{OY + OH - bh - 8:.1f}", labelled[i], 13, col, "middle", "bold"))
    s.append(text(OX + 6 * bw, OY + OH + 17, "12 major keys", 12, MUTED, "middle"))
    s.append(text(OX + 18 * bw, OY + OH + 17, "12 minor keys", 12, MUTED, "middle"))
    ty = OY + OH - OH * 0.4 / 0.5
    s.append(f'<line x1="{OX - 6}" y1="{ty:.1f}" x2="{OX + OW + 6}" y2="{ty:.1f}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="6 4"/>')
    s.append(text(OX + OW + 14, f"{ty + 4:.1f}", "0.4", 13, INK, "start", "bold"))
    s.append(text(OX + OW + 14, f"{ty + 21:.1f}", "tallest bar above the line:", 12, MUTED, "start"))
    s.append(text(OX + OW + 14, f"{ty + 37:.1f}", "“sure”. Below it: “unsure”.", 12, MUTED, "start"))
    # --- model box
    MX, MY, MW, MH = 60, 330, 640, 300
    s.append(arrow(MX + 250, MY - 6, MX + 250, OY + OH + 34, INK, 3))
    s.append(f'<rect x="{MX}" y="{MY}" width="{MW}" height="{MH}" rx="14" fill="#f4f2fd" stroke="{INK}" stroke-width="2.5"/>')
    s.append(text(MX + MW / 2, MY + 26, "The model: a small neural network", 15, INK, "middle", "bold"))
    # tiny network drawing, bottom to top: inputs, hidden units, one score
    CX = MX + 250
    rows = [(MY + 245, 9, 9), (MY + 150, 6, 9), (MY + 68, 1, 13)]      # (y, number of nodes, radius)
    xs = lambda n: [CX + (i - (n - 1) / 2) * 26 for i in range(n)]
    pts = [[(x, y) for x in xs(n)] for y, n, _ in rows]
    for a_, b_ in zip(pts, pts[1:]):
        for (x1, y1) in a_:
            for (x2, y2) in b_:
                s.append(f'<line x1="{x1:.1f}" y1="{y1}" x2="{x2:.1f}" y2="{y2}" stroke="#b9b4e6" stroke-width="1"/>')
    for li, layer in enumerate(pts):
        for (x, y) in layer:
            s.append(f'<circle cx="{x:.1f}" cy="{y}" r="{rows[li][2]}" fill="{"#ffffff" if li < 2 else ACC}" stroke="{ACC}" stroke-width="2"/>')
    LX = MX + 134
    s.append(text(LX, rows[0][0] + 4, "36 inputs", 12, MUTED, "end"))
    s.append(text(LX, rows[1][0] + 4, "16 hidden units", 12, MUTED, "end"))
    s.append(text(LX, rows[2][0] + 4, "one score", 12, MUTED, "end"))
    s.append(text(LX, rows[0][0] + 20, "(three chroma vectors)", 11, MUTED, "end"))
    TX = MX + 400
    for i, line in enumerate(("The same network scores", "each of the 24 keys in turn.", "For each candidate key the", "chroma vectors are first", "rotated so that its tonic", "comes first. One set of", "weights for major, one", "for minor.")):
        s.append(text(TX, MY + 90 + i * 18, line, 12, INK))
    # --- weights box
    WX, WY, WW, WH = 760, 370, 190, 190
    s.append(f'<rect x="{WX}" y="{WY}" width="{WW}" height="{WH}" rx="12" fill="#ffffff" stroke="{INK}" stroke-width="2.5"/>')
    for i, (line, bold) in enumerate((("WEIGHTS", True), ("about 1,300 numbers,", False), ("learned from", False), ("5,149 songs with", False), ("known keys", False), ("(never the test songs)", False))):
        s.append(text(WX + WW / 2, WY + 36 + i * 26, line, 15 if bold else 13, ACC if bold else INK, "middle", "bold" if bold else "normal"))
    s.append(arrow(WX - 4, WY + WH / 2, MX + MW + 8, WY + WH / 2, INK, 3))
    # --- bottom: chroma vector input
    grid, cols, rows, top = spectrogram_cells()
    vec = chroma_of(grid, rows, top, range(cols))
    IX, IY, IW, IH = 160, 676, 300, 62
    s.append(arrow(MX + 250, IY - 34, MX + 250, MY + MH + 8, INK, 3))
    s.append(bars(IX, IY + IH, IW, IH, vec, label_size=11))
    s.append(text(IX + IW + 20, IY + 14, "What goes in: the chroma vector of", 13, INK, "start", "bold"))
    s.append(text(IX + IW + 20, IY + 32, "the 20 seconds of song, 12 numbers.", 13, INK, "start", "bold"))
    s.append(text(IX + IW + 20, IY + 52, "The app makes three versions of it, using", 12, MUTED, "start"))
    s.append(text(IX + IW + 20, IY + 68, "slightly different ways of listening: 36 numbers.", 12, MUTED, "start"))
    s.append("</svg>")
    return "".join(s)


if __name__ == "__main__":
    (OUT / "fig-model.svg").write_text(figure_model(), encoding="utf-8")
    print("wrote", OUT / "fig-model.svg")
