# Proposal

LaTeX source of the project proposal, using Springer's LNCS template (`llncs.cls`, `splncs04.bst`).

## Compile to PDF

Install [Tectonic](https://tectonic-typesetting.github.io) once (a small TeX engine that downloads only the packages it needs):

```sh
brew install tectonic
```

Then, in this folder:

```sh
tectonic main.tex
```

This writes `main.pdf` next to `main.tex`. Tectonic runs BibTeX and repeats the LaTeX passes on its own. The first run needs internet to fetch packages; later runs use the cache.

With a full TeX Live or MacTeX install, `latexmk -pdf main.tex` works too.

## Figures

`figures/schedule.pdf` and `figures/architecture.pdf` are generated. After changing `figures/make_figures.py`, run it from the repository root:

```sh
uv run --no-project --with matplotlib python proposal/figures/make_figures.py
```

## Layout

- `main.tex`: the proposal
- `references.bib`: bibliography
- `figures/`: figures and the script that draws them
- `sources_bibtex/`: official BibTeX of every source, as downloaded
