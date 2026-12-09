"""Draws the E0 figure of every measured call for the slides: Arial, TUM colours, sized 1:1 for the slide.

    uv run --no-project --with matplotlib python proposal/presentation/make_e0_figures.py

Reads the measured calls in E0/runs/ through E0/scripts/summarize_e0.py (the same loading, smoke-test
filter and rules as the E0 summary), so the slides always show the numbers of the summary.
The full figure for the report is E0/plots/e0_latency (scripts/plot_results.py); this is a reduced
version: role colours instead of cost tiers, no pre-selection estimates, no smoke-test rows.
The other E0 slide shows the pre-selection plot E0/plots/api_selection.png as it is (see build_slides.py).
"""

from __future__ import annotations

import contextlib
import io
import random
import sys
import tomllib
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, NullLocator

HERE = Path(__file__).resolve().parent
E0 = HERE.parent.parent / "E0"
OUT = HERE / "figures"
sys.path.insert(0, str(E0 / "scripts"))
from summarize_e0 import drop_smoke_tests, load_calls, pick, setting, summarize  # noqa: E402

MIN_CALLS = 10  # as summarize_e0.py: fewer measured calls in a run = smoke test

# TUM colours, as in build_slides.py: fast = orange, slow = blue
ORANGE = "#E37222"
BLUE = "#0065BD"
NAVY = "#003359"
INK = "#1A1A1A"
GRAY = "#66707B"
LOCAL = "#99A1A9"
BORDER = "#D7E2EC"

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
    "font.size": 8,
    "axes.edgecolor": GRAY,
    "axes.labelcolor": INK,
    "axes.linewidth": 0.7,
    "xtick.color": GRAY,
    "ytick.color": GRAY,
    "xtick.labelcolor": INK,
    "ytick.labelcolor": INK,
    "xtick.major.size": 2.5,
    "ytick.major.size": 2.5,
    "figure.facecolor": "white",
    "savefig.facecolor": "white",
})


def short(name: str) -> str:
    return name.replace(" @ ", " · ")


def role_color(r: dict) -> str:
    return LOCAL if r["backend"] == "mlx" else (ORANGE if r["role"] == "fast" else BLUE)


def log_x(ax, ticks, lo, hi) -> None:
    ax.set_xscale("log")
    ax.set_xlim(lo, hi)
    ax.xaxis.set_major_locator(FixedLocator(ticks))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.set_xticklabels([f"{t:g}" for t in ticks])


def save(fig, name: str) -> None:
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / f"{name}.png", dpi=300)
    plt.close(fig)
    print("wrote", OUT / f"{name}.png")


def calls_figure(rows: list[dict], kept: list[dict], fast: dict, slow: dict) -> None:
    """Every measured call, one row per setting, with the numbers the rules use on the right."""
    full = [r for r in rows if r["image_scale"] == 1.0]
    groups = [
        ("Fast candidates · API · 3 frames",
         sorted([r for r in full if r["backend"] == "openrouter" and r["role"] == "fast" and r["kind"] == "single"],
                key=lambda r: r["latency_p90_s"])),
        ("Fast candidates · local, on the laptop · 3 frames",
         sorted([r for r in full if r["backend"] == "mlx"], key=lambda r: r["latency_p90_s"])),
        ("Slow candidates · API · 10 frames",
         sorted([r for r in full if r["role"] == "slow" and r["images"] == 10], key=lambda r: r["latency_p90_s"])),
    ]
    lines: list[tuple[str, object]] = []
    for title, members in groups:
        lines.append(("group", title))
        lines += [("row", r) for r in members]

    width, height = 9.3, 3.0
    ax_left, ax_right = 2.25, 6.35  # inches
    fig = plt.figure(figsize=(width, height))
    ax = fig.add_axes((ax_left / width, 0.15, (ax_right - ax_left) / width, 0.83))
    log_x(ax, [0.5, 1, 2, 5, 10, 20, 50], 0.38, 60)
    ax.set_ylim(-len(lines) + 0.45, 0.6)
    ax.set_yticks([])
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="x", color=BORDER, lw=0.6)
    ax.set_axisbelow(True)
    ax.set_xlabel("Time per call (s, log scale); one dot per call")
    ax.axvline(1, color=ORANGE, lw=1.1, ls=(0, (4, 2)), zorder=1)
    ax.axvline(10, color=BLUE, lw=1.1, ls=(0, (4, 2)), zorder=1)
    ax.text(1.05, 0, "fast rule: p90 < 1 s", color=ORANGE, va="center", fontweight="bold")
    ax.text(10.5, 0, "slow rule: p90 < 10 s", color=BLUE, va="center", fontweight="bold")

    # text outside the axes: x in figure inches, y in data rows
    blend = matplotlib.transforms.blended_transform_factory(fig.dpi_scale_trans, ax.transData)
    columns = [(6.75, "MMMU-Pro"), (7.35, "valid"), (7.95, "p90"), (8.6, "€ / 1000\ncalls"), (9.1, "passes\nrule")]
    for x, head in columns:
        fig.text(x, 0, head, transform=blend, ha="center", va="center", color=GRAY, fontsize=7.5, linespacing=0.95)

    jitter = random.Random(0)
    by_setting: dict[tuple, list[dict]] = {}
    for c in kept:
        by_setting.setdefault(setting(c), []).append(c)
    for index, (kind, item) in enumerate(lines):
        y = -index
        if kind == "group":
            fig.text(0.0, y, item, transform=blend, va="center", fontweight="bold", color=INK)
            continue
        r = item
        is_pick = r is fast or r is slow
        fig.text(ax_left - 0.1, y, short(r["candidate"]), transform=blend, ha="right", va="center",
                 fontweight="bold" if is_pick else "normal", color=NAVY if is_pick else INK)
        calls = [c for c in by_setting[(r["candidate"], r["kind"], r["images"], r["image_scale"])]
                 if c.get("latency_s") is not None]
        color = role_color(r)
        for valid in (True, False):
            xs = [c["latency_s"] for c in calls if bool(c["valid"]) == valid]
            ys = [y + jitter.uniform(-0.24, 0.24) for _ in xs]
            if valid:
                ax.scatter(xs, ys, s=9, color=color, alpha=0.75, edgecolors="none", zorder=3)
            else:
                ax.scatter(xs, ys, s=13, marker="x", color=INK, linewidths=0.7, zorder=3)
        ax.plot([r["latency_median_s"]] * 2, [y - 0.27, y + 0.27], color=INK, lw=0.8, zorder=4)
        ax.plot([r["latency_p90_s"]] * 2, [y - 0.33, y + 0.33], color=INK, lw=2.2, zorder=4, solid_capstyle="butt")
        if is_pick:
            ax.scatter(r["latency_p90_s"], y, s=150, facecolors="none", edgecolors=NAVY, linewidths=1.4, zorder=5)
        cost = "0" if r["backend"] == "mlx" else f"{r['cost_eur_per_call'] * 1000:.2f}"
        verdict = "pick" if is_pick else ("yes" if r.get("passes_rules") else "no")
        values = [f"{r['mmmu_pro']:.1f}", f"{r['valid_rate']:.0%}".replace("%", " %"),
                  f"{r['latency_p90_s']:.2f} s", cost, verdict]
        for (x, _), value in zip(columns, values):
            fig.text(x, y, value, transform=blend, ha="center", va="center", fontsize=7.5,
                     fontweight="bold" if is_pick and value == verdict else "normal",
                     color=NAVY if is_pick and value == verdict else INK)
    save(fig, "e0_calls")


def main() -> None:
    config = tomllib.loads((E0 / "config.toml").read_text())
    calls = load_calls(sorted(p for p in (E0 / "runs").iterdir() if p.is_dir()))
    kept = drop_smoke_tests(calls, MIN_CALLS, verbose=False)
    rows = summarize(kept, config["run"]["eur_usd"])
    with contextlib.redirect_stdout(io.StringIO()):
        fast, slow = pick(rows, config)
    calls_figure(rows, kept, fast, slow)


if __name__ == "__main__":
    main()
