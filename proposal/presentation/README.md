# Proposal presentation

`Kogler_Proposal_Presentation.pptx` is the proposal talk (15 slides plus 3 backup slides, about 14 minutes) on the official TUM slide template. Its content follows `proposal/main.tex`, and every slide has speaker notes.

## Rebuild

From the repository root:

```sh
uv run --no-project --with python-pptx python proposal/presentation/build_slides.py
```

Each slide is one function in `build_slides.py` (`s_motivation`, `s_timeline`, ...), listed in order in `build()`. To add a slide, write a new function and add it to that list. The E0 slides are `s_e0_candidates` and `s_e0_calls`, after `s_selection`.

Editing the `.pptx` directly in PowerPoint works too, but a rebuild overwrites those edits.

## Other files

- `template/TUM_template.pptx`: the TUM template (masters, layouts, theme, logo) with no slides, extracted from a finished TUM deck by `extract_template.py`. `template/tum_glockenturm.jpg` is the bell-tower drawing of the title slide.
- `figures/schedule.png`: the interaction-mode figure of the proposal, redrawn in Arial and TUM colours by `make_slide_figures.py` (`uv run --no-project --with matplotlib python proposal/presentation/make_slide_figures.py`). It reuses the drawing code in `proposal/figures/make_figures.py`, so both figures always show the same thing.
- E0: slide `s_e0_candidates` shows only the two pre-selection plots `E0/plots/api_selection.png` and `local_selection.png` (made by `E0/scripts/plot_selection.py` before the measurement, circles = the candidates measured), side by side at the same scale, as large as the slide allows: the footnotes and the empty band above the API legend are cropped off in `build_slides.py`. `figures/e0_calls.png` (slide `s_e0_calls`) is drawn by `make_e0_figures.py` (`uv run --no-project --with matplotlib python proposal/presentation/make_e0_figures.py`) from the runs in `E0/runs/`, with the same loading and rules as `E0/scripts/summarize_e0.py`; it is a reduced version of the report figure `E0/plots/e0_latency`: role colours (fast orange, slow blue, local grey) instead of cost tiers, no pre-selection estimates, no smoke-test rows. Rerun it after new E0 runs, then rebuild the deck; the numbers in the slide text and notes are typed in `build_slides.py` and need updating by hand. If a pre-selection plot is redrawn with a different layout, adjust the pixel boxes in `s_e0_candidates`.
