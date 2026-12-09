"""Redraws the proposal's interaction-mode figure for the slides: Arial and TUM colours.

    uv run --no-project --with matplotlib python proposal/presentation/make_slide_figures.py

Reuses the drawing code of `proposal/figures/make_figures.py` unchanged and only swaps fonts,
colours and the output folder, so the slide figure always shows the same content as the proposal.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "figures" / "make_figures.py"
OUT = HERE / "figures"
BOLD_MARK = "__bold_sans__"

spec = importlib.util.spec_from_file_location("proposal_figures", SOURCE)
figures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(figures)

# TUM colours: slow = TUM blue, fast = TUM orange, as on the slides
figures.SLOW = "#0065BD"
figures.FAST = "#E37222"
figures.HELD = "#4D5157"
figures.IDLE = "#D7E2EC"
figures.INK = "#1A1A1A"
figures.SECONDARY = "#66707B"
figures.BOLD = BOLD_MARK
figures.OUT = OUT

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "mathtext.fontset": "dejavusans",
        "axes.formatter.use_mathtext": False,
    }
)

# the proposal code asks for bold headings through family=BOLD (a Computer Modern bold face)
_text = Axes.text


def _text_with_bold_sans(self, *args, **kwargs):
    if kwargs.get("family") == BOLD_MARK:
        kwargs["family"] = "sans-serif"
        kwargs["fontweight"] = "bold"
    return _text(self, *args, **kwargs)


Axes.text = _text_with_bold_sans


def heading(axis, y: float, text: str) -> None:
    """Arial is wider than Computer Modern: smaller and a little higher, clear of the frame markers."""
    axis.text(-1.32, y + 0.07, text, ha="left", va="center", color=figures.INK, fontsize=7.8, family=BOLD_MARK)


figures.heading = heading


def save(figure, name: str) -> None:
    OUT.mkdir(exist_ok=True)
    figure.savefig(OUT / f"{name}.png", dpi=300)
    plt.close(figure)
    print("wrote", OUT / f"{name}.png")


figures.save = save

if __name__ == "__main__":
    figures.schedule_figure()
