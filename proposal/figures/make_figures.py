"""Draws the two concept figures of the proposal as vector PDFs (plus PNG copies for a quick look).

    uv run --no-project --with matplotlib python proposal/figures/make_figures.py

Colours are the blue and orange of the prototype's report, and every element is also labelled or
hatched, so the figures stay readable in a greyscale print.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

OUT = Path(__file__).resolve().parent
SLOW = "#2a78d6"
FAST = "#eb6834"
HELD = "#52514e"
IDLE = "#e1e0d9"
INK = "#0b0b0b"
SECONDARY = "#52514e"
BOLD = "cmb10"  # Computer Modern Bold; cmr10 itself has no bold weight

plt.rcParams.update(
    {
        "font.family": "serif",
        "font.serif": ["cmr10", "DejaVu Serif"],
        "mathtext.fontset": "cm",
        "axes.formatter.use_mathtext": True,
        "font.size": 8,
        "pdf.fonttype": 42,
        "savefig.facecolor": "white",
    }
)


def save(figure, name: str) -> None:
    figure.savefig(OUT / f"{name}.pdf")
    figure.savefig(OUT / f"{name}.png", dpi=220)
    plt.close(figure)


# ---------------------------------------------------------------- figure 1: who may look and act when

END = 4.2  # seconds shown
BAR = 0.34  # track height


def track(axis, y: float, label: str, blocks: list[tuple[float, float]], color: str, hatch: str | None = None,
          height: float = BAR) -> None:
    axis.add_patch(Rectangle((0, y), END, height, facecolor="white", edgecolor=IDLE, linewidth=0.6))
    for start, stop in blocks:
        if start >= END:
            continue
        axis.add_patch(
            Rectangle((start, y), min(stop, END) - start, height, facecolor=color, edgecolor="white", linewidth=0.7, hatch=hatch)
        )
    axis.text(-0.08, y + height / 2, label, ha="right", va="center", color=SECONDARY)


def looks(axis, y: float, times: list[float], size: float = 9, height: float = BAR) -> None:
    """A small triangle wherever the agent takes a new frame."""
    times = [moment for moment in times if moment <= END]
    axis.scatter(times, [y + height + 0.1] * len(times), marker="v", s=size, color=INK, linewidths=0, zorder=3)


def heading(axis, y: float, text: str) -> None:
    axis.text(-1.32, y, text, ha="left", va="center", color=INK, fontsize=8.5, family=BOLD)


def schedule_figure() -> None:
    figure, axis = plt.subplots(figsize=(4.8, 2.65))
    step = 0.25
    fast_blocks = [(i * step, (i + 1) * step) for i in range(int(END / step) + 1)]

    # (a) sequential: think 1 s, hold 0.4 s, and only then look again
    heading(axis, 8.0, "(a) Sequential")
    thinks = [(0.0, 1.0), (1.4, 2.4), (2.8, 3.8)]
    track(axis, 7.33, "model thinks", thinks, SLOW)
    looks(axis, 7.33, [start for start, _ in thinks])
    track(axis, 6.83, "input held", [(1.0, 1.4), (2.4, 2.8), (3.8, END)], HELD)

    # (b) asynchronous: thinks back to back, input stays held
    heading(axis, 6.2, "(b) Asynchronous")
    thinks = [(float(i), float(i + 1)) for i in range(5)]
    track(axis, 5.53, "model thinks", thinks, SLOW)
    looks(axis, 5.53, [start for start, _ in thinks])
    track(axis, 5.03, "input held", [(float(i), float(i + 1)) for i in range(1, 5)], HELD)

    # (c) staggered asynchronous inference (Riemer et al.): three calls of one model, a third of a second apart
    heading(axis, 4.4, "(c) Staggered asynchronous, three calls in flight")
    calls, thin = 3, 0.2
    for call in range(calls):
        offset = call / calls
        blocks = [(offset + i, offset + i + 1.0) for i in range(5)]
        track(axis, 3.84 - call * 0.27, "calls think" if call == 1 else "", blocks, SLOW, height=thin)
    looks(axis, 3.84, [i / calls for i in range(int(END * calls) + 1)], size=5, height=thin)
    track(axis, 2.8, "input held", [(1.0 + i / calls, 1.0 + (i + 1) / calls) for i in range(int(END * calls))], HELD)

    # (d) fast and slow together
    heading(axis, 2.12, "(d) Fast and slow together (proposed)")
    track(axis, 1.45, "slow thinks", [(0.0, 2.0), (2.0, 4.0), (4.0, END)], SLOW)
    looks(axis, 1.45, [0.0, 2.0, 4.0])
    track(axis, 0.55, "fast thinks", fast_blocks, FAST, hatch="////")
    looks(axis, 0.55, [start for start, _ in fast_blocks], size=5)
    track(axis, 0.05, "input held", [(start + step, stop + step) for start, stop in fast_blocks], HELD)
    for moment in (2.0, 4.0):  # the slow system hands a new subgoal to the fast one
        axis.add_patch(
            FancyArrowPatch((moment, 1.45), (moment, 0.55 + BAR + 0.2), arrowstyle="-|>", mutation_scale=7, color=INK, linewidth=0.9)
        )
    axis.text(2.07, 1.28, "new subgoal", ha="left", va="center", color=INK, fontsize=7)

    axis.set_xlim(-1.35, END + 0.02)
    axis.set_ylim(-0.45, 8.25)
    axis.set_yticks([])
    axis.set_xticks([0, 1, 2, 3, 4])
    axis.set_xlabel("time in the world (s)", color=SECONDARY, labelpad=2)
    axis.tick_params(axis="x", length=2, color=SECONDARY, labelcolor=SECONDARY, pad=2)
    for side in ("top", "left", "right"):
        axis.spines[side].set_visible(False)
    axis.spines["bottom"].set_bounds(0, END)
    axis.spines["bottom"].set_color(SECONDARY)
    axis.scatter([-1.25], [-0.27], marker="v", s=9, color=INK, linewidths=0, clip_on=False)
    axis.text(-1.15, -0.27, "new frame taken", ha="left", va="center", color=SECONDARY, fontsize=7)
    figure.subplots_adjust(left=0.01, right=0.995, top=0.995, bottom=0.14)
    save(figure, "schedule")


# ---------------------------------------------------------------- figure 2: the planned agent


def box(axis, x: float, y: float, w: float, h: float, title: str, lines: str, edge: str = SECONDARY, fill: str = "white",
        dashed: bool = False) -> None:
    axis.add_patch(
        FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.012", facecolor=fill, edgecolor=edge,
                       linewidth=0.9, linestyle="--" if dashed else "-")
    )
    if lines:
        axis.text(x + w / 2, y + h * 0.66, title, ha="center", va="center", color=INK, fontsize=8, family=BOLD)
        axis.text(x + w / 2, y + h * 0.3, lines, ha="center", va="center", color=SECONDARY, fontsize=7, linespacing=1.25)
    else:
        axis.text(x + w / 2, y + h / 2, title, ha="center", va="center", color=INK, fontsize=8, family=BOLD)


def arrow(axis, start: tuple[float, float], stop: tuple[float, float], label: str = "", dashed: bool = False,
          label_at: tuple[float, float] | None = None, align: str = "center", bend: float = 0.0) -> None:
    axis.add_patch(
        FancyArrowPatch(start, stop, arrowstyle="-|>", mutation_scale=7, color=INK, linewidth=0.9,
                        linestyle="--" if dashed else "-", connectionstyle=f"arc3,rad={bend}", shrinkA=0, shrinkB=0)
    )
    if label:
        x, y = label_at or ((start[0] + stop[0]) / 2, (start[1] + stop[1]) / 2)
        axis.text(x, y, label, ha=align, va="center", color=SECONDARY, fontsize=7, linespacing=1.2)


def architecture_figure() -> None:
    """The proposed agent on the benchmark platform. VLM workers have coloured frames, code workers dashed ones."""
    figure, axis = plt.subplots(figsize=(4.8, 3.3))
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1)
    axis.axis("off")

    # the benchmark side
    box(axis, 0.01, 0.57, 0.235, 0.36, "3D world", "browser, fixed 60 Hz,\nnever waits;\nseeded task details")
    box(axis, 0.01, 0.20, 0.235, 0.17, "Hidden evaluator", "metrics from\nstate and log")
    arrow(axis, (0.1275, 0.57), (0.1275, 0.37), "private\nstate", label_at=(0.14, 0.47), align="left")

    # the agent: any number of concurrent workers
    axis.add_patch(Rectangle((0.33, 0.165), 0.665, 0.82, facecolor="none", edgecolor=SECONDARY, linewidth=0.8,
                             linestyle=(0, (4, 3))))
    axis.text(0.345, 0.955, "Agent: concurrent workers", ha="left", va="center", color=INK, fontsize=8, family=BOLD)
    box(axis, 0.56, 0.73, 0.425, 0.19, "Fast worker: small VLM", "last 3 frames + subgoal\n$\\rightarrow$ action list, help flag", edge=FAST)
    box(axis, 0.35, 0.53, 0.17, 0.15, "Executor", "actions $\\rightarrow$ key\nevents at ticks", dashed=True)
    box(axis, 0.56, 0.49, 0.20, 0.15, "Subgoal", "set by slow worker", dashed=True)
    box(axis, 0.785, 0.49, 0.20, 0.15, "Trigger", "continuous or help", dashed=True)
    box(axis, 0.56, 0.20, 0.425, 0.19, "Slow worker: larger VLM (API)", "fast worker's frames + subgoal + memory\n$\\rightarrow$ new subgoal, memory", edge=SLOW)

    arrow(axis, (0.66, 0.64), (0.66, 0.73), "read", label_at=(0.672, 0.685), align="left")
    arrow(axis, (0.885, 0.73), (0.885, 0.64), "help", dashed=True, label_at=(0.897, 0.685), align="left")
    arrow(axis, (0.885, 0.49), (0.885, 0.39), "call", label_at=(0.897, 0.44), align="left")
    arrow(axis, (0.66, 0.39), (0.66, 0.49), "write", label_at=(0.672, 0.44), align="left")
    arrow(axis, (0.56, 0.775), (0.52, 0.655), "actions", label_at=(0.525, 0.725), align="right")

    # pixels out, inputs in
    arrow(axis, (0.245, 0.85), (0.56, 0.85), "recent frames", label_at=(0.445, 0.885))
    arrow(axis, (0.35, 0.61), (0.245, 0.65), "inputs", label_at=(0.29, 0.68))
    arrow(axis, (0.245, 0.585), (0.56, 0.27), "frames", label_at=(0.42, 0.47), align="left")

    # every worker and the world write one shared log
    box(axis, 0.01, 0.015, 0.985, 0.10, "Shared log, stamped in ticks",
        "frames used, prompts, outputs, reasoning, tokens, cost, subgoals, memory, trigger events, inputs, world state")
    arrow(axis, (0.66, 0.165), (0.66, 0.115))
    arrow(axis, (0.1275, 0.115), (0.1275, 0.20))
    figure.subplots_adjust(left=0, right=1, top=1, bottom=0)
    save(figure, "architecture")


if __name__ == "__main__":
    schedule_figure()
    architecture_figure()
    print("wrote", ", ".join(sorted(p.name for p in OUT.glob("*.pdf"))))
