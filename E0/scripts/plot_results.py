"""E0 result figures for the report and the presentation, in the style of the pre-selection
plots (scripts/plot_selection.py).

  plots/e0_result.{png,pdf}
      The counterpart of api_selection: MMMU-Pro vs. MEASURED p90 time per call, colour =
      measured cost per call. Fast candidates (3 images), slow candidates at 10 images, the
      local models at full and half image size; orange ring = picked by the proposal's rules.
      Zoom on the fast API candidates with a numbered key.

  plots/e0_latency.{png,pdf}
      Every measured call, one row per setting: time per call (log) with median, p90 and the
      pre-selection estimate; next to each row MMMU-Pro, valid answers, p90, cost and whether
      the setting passes its rule. Also shows the five local models dropped after the 5-call
      smoke test.

Data: runs/ (smoke tests dropped run by run, as in summarize_e0.py) and
data/api_candidates.csv (the pre-selection estimates).

Run from E0/:
    uv run python scripts/plot_results.py
"""

from __future__ import annotations

import contextlib
import csv
import io
import random
import statistics
import tomllib
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
from matplotlib.gridspec import GridSpec  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402
from matplotlib.transforms import blended_transform_factory  # noqa: E402

from summarize_e0 import drop_smoke_tests, load_calls, pick, setting, summarize  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PLOTS = ROOT / "plots"
MIN_CALLS = 10            # as summarize_e0.py: fewer measured calls in a run = smoke test
RUN_DATE = "2 Dec 2026"

# ---- style: as in plot_selection.py (dataviz reference palette, light) ------------------
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
GRID = "#e6e5e1"
LOCAL = "#8f8e89"     # local models: no cost per call
PICK = "#eb6834"      # orange ring: picked by the rules
TIER_EDGES_EUR = [0.0005, 0.001, 0.002]
TIER_COLORS = ["#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]  # one blue hue, cheap -> expensive
TIER_LABELS = ["< 0.0005 €", "0.0005 – 0.001 €", "0.001 – 0.002 €", "≥ 0.002 €"]

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK_2, "xtick.color": INK_2,
    "ytick.color": INK_2, "text.color": INK, "font.size": 9, "axes.titlesize": 10,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.6, "legend.frameon": False,
})


def tier(cost_eur: float) -> int:
    return next((i for i, e in enumerate(TIER_EDGES_EUR) if cost_eur < e), len(TIER_EDGES_EUR))


def color_of(r: dict) -> str:
    return TIER_COLORS[tier(r["cost_eur_per_call"])] if r["backend"] == "openrouter" else LOCAL


def split(name: str) -> tuple[str, str]:
    """'Gemma 4 31B @ ModelRun' -> ('Gemma 4 31B', 'ModelRun'); local models: (name, '')."""
    model, _, provider = name.partition(" @ ")
    return model, provider


def log_axis(a, ticks: list[float], lo: float, hi: float, labelsize: float | None = None) -> None:
    a.set_xscale("log")
    a.set_xticks(ticks)
    a.set_xticklabels([f"{t:g}" for t in ticks], fontsize=labelsize)
    a.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    a.set_xlim(lo, hi)


def estimates() -> dict[str, float]:
    """Pre-selection estimate of the time per call (public data, median) per API candidate."""
    out = {}
    for r in csv.DictReader(open(ROOT / "data" / "api_candidates.csv", encoding="utf-8")):
        if "True" in (r["sel_fast"], r["sel_slow"], r["fallback"]):
            model = r["name"].replace(" (Non-reasoning)", "").replace(" 1017", "")
            out[f"{model} @ {r['provider'].replace(' [by Modular]', '')}"] = float(r["est_time_s"])
    return out


# ======================================================================================
def result_figure(rows: list[dict], fast: dict | None, slow: dict | None, config: dict,
                  n_dropped: int) -> None:
    rules, rule_img = config["rules"], config["roles"]["slow"]["rule_images"]
    # fast candidates as fast model only; fast models also run as slow worker (--as-role slow) stay out
    api_fast = sorted([r for r in rows if r["backend"] == "openrouter" and r["role"] == "fast"
                       and r["kind"] == "single"], key=lambda r: r["latency_p90_s"])
    api_slow = sorted([r for r in rows if r["backend"] == "openrouter" and r["role"] == "slow"
                       and r["images"] == rule_img], key=lambda r: -r["mmmu_pro"])
    local = [r for r in rows if r["backend"] == "mlx"]
    picks = [r for r in (fast, slow) if r]

    fig = plt.figure(figsize=(11.5, 6.4))
    gs = GridSpec(2, 2, figure=fig, width_ratios=[2.3, 1], height_ratios=[1.05, 1],
                  wspace=0.12, hspace=0.32)
    ax = fig.add_subplot(gs[:, 0])
    az = fig.add_subplot(gs[0, 1])
    key = fig.add_subplot(gs[1, 1])
    key.axis("off")

    def draw(a, small=False):
        k = 0.85 if small else 1.0
        for name in {r["candidate"] for r in local}:   # full size -> half size, as an arrow
            pts = sorted([r for r in local if r["candidate"] == name], key=lambda r: -r["image_scale"])
            for p, q in zip(pts, pts[1:]):
                a.annotate("", xy=(q["latency_p90_s"], q["mmmu_pro"]), xytext=(p["latency_p90_s"], p["mmmu_pro"]),
                           arrowprops=dict(arrowstyle="-|>", color=LOCAL, lw=0.8, shrinkA=5, shrinkB=6,
                                           mutation_scale=8), zorder=2)
            for r in pts:
                full = r["image_scale"] == 1.0
                a.scatter(r["latency_p90_s"], r["mmmu_pro"], s=34 * k, marker="o",
                          facecolors=LOCAL if full else SURFACE, edgecolors=SURFACE if full else LOCAL,
                          linewidths=0.8 if full else 1.4, zorder=3)
        for r in api_fast + api_slow:
            a.scatter(r["latency_p90_s"], r["mmmu_pro"], s=(34 if r["role"] == "fast" else 44) * k,
                      marker="o" if r["role"] == "fast" else "^", color=color_of(r),
                      edgecolors=SURFACE, linewidths=0.8, zorder=3)
        a.scatter([r["latency_p90_s"] for r in picks], [r["mmmu_pro"] for r in picks], s=130 * k,
                  facecolors="none", edgecolors=PICK, linewidths=1.8, zorder=4)

    # --- main panel
    draw(ax)
    for x, text, ha in ((rules["fast_p90_s"], " fast: p90 < 1 s", "left"),
                        (rules["slow_p90_s"], "slow: p90 < 10 s ", "right")):
        ax.axvline(x, color=INK, linewidth=1.0, zorder=1)
        ax.text(x, 83.5, text, fontsize=7.8, color=INK, va="top", ha=ha)
    for r in api_slow:                   # direct labels, left of the slow models
        model, provider = split(r["candidate"])
        ax.annotate(f"{model} · {provider}", (r["latency_p90_s"], r["mmmu_pro"]), xytext=(-11, 0),
                    textcoords="offset points", fontsize=7.8, color=INK, ha="right", va="center")
    for r in local:
        full = r["image_scale"] == 1.0
        text = (f"{r['candidate']} · {r['valid_rate']:.0%} valid" if full
                else f"half-size images · {r['valid_rate']:.0%} valid")
        ax.annotate(text, (r["latency_p90_s"], r["mmmu_pro"]), xytext=(0, 8 if full else -9),
                    textcoords="offset points", fontsize=7.4, color=INK if full else INK_2,
                    ha="center", va="bottom" if full else "top", zorder=6,
                    bbox=dict(boxstyle="square,pad=0.15", facecolor=SURFACE, edgecolor="none"))
    zx0, zx1, zy0, zy1 = 0.66, 2.2, 68.6, 71.7
    ax.add_patch(Rectangle((zx0, zy0), zx1 - zx0, zy1 - zy0, fill=False, edgecolor=INK_2,
                           linewidth=0.7, zorder=5))
    ax.text(zx0, zy0 - 0.8, "zoom →", fontsize=7, color=INK_2, va="top")
    log_axis(ax, [0.5, 1, 2, 5, 10], 0.42, 13)
    ax.set_ylim(20, 84)
    ax.set_xlabel("Measured time per call, 90th percentile of 50 calls, s (log)")
    ax.set_ylabel("MMMU-Pro, % (Artificial Analysis)")
    ax.set_title("E0 result: quality vs. measured time per call, colour = measured cost per call",
                 loc="left", color=INK)

    # --- zoom panel: the fast API candidates, numbered
    draw(az, small=True)
    az.axvline(rules["fast_p90_s"], color=INK, linewidth=1.0)
    log_axis(az, [0.7, 1, 1.5, 2], zx0, zx1, labelsize=7)
    az.set_ylim(zy0, zy1)
    az.tick_params(axis="y", labelsize=7)
    az.set_title("Zoom: fast API candidates", loc="left", color=INK, fontsize=9)
    lines = []
    for n, r in enumerate(api_fast, 1):
        az.annotate(str(n), (r["latency_p90_s"], r["mmmu_pro"]), xytext=(0, 9), textcoords="offset points",
                    fontsize=7.5, fontweight="bold", color=INK, ha="center", va="bottom")
        model, provider = split(r["candidate"])
        mark = "  ← picked" if r is fast else ""
        lines.append(f"{n}  {model} · {provider}{mark}\n"
                     f"    p90 {r['latency_p90_s']:.2f} s · MMMU-Pro {r['mmmu_pro']:.1f} · "
                     f"{r['valid_rate']:.0%} valid · {1000 * r['cost_eur_per_call']:.2f} € / 1000 calls")
    slow_lines = []
    for r in api_slow:
        model, provider = split(r["candidate"])
        mark = "  ← picked" if r is slow else ""
        slow_lines.append(f"•  {model} · {provider}{mark}\n"
                          f"    p90 {r['latency_p90_s']:.2f} s · MMMU-Pro {r['mmmu_pro']:.1f} · "
                          f"{r['valid_rate']:.0%} valid · {1000 * r['cost_eur_per_call']:.2f} € / 1000 calls")
    key.text(0.0, 1.0, "Fast candidates (3 images, zoom numbers)\n" + "\n".join(lines)
             + f"\n\nSlow candidates ({rule_img} images)\n" + "\n".join(slow_lines),
             transform=key.transAxes, fontsize=7.2, color=INK, va="top", ha="left", linespacing=1.35)

    # --- legend + footnote
    handles = [plt.Line2D([], [], marker="s", ls="", color=c, markersize=8, label=f"{t} per call")
               for c, t in zip(TIER_COLORS, TIER_LABELS)]
    handles += [
        plt.Line2D([], [], marker="o", ls="", color=INK_2, markersize=6, label="fast candidate (3 images)"),
        plt.Line2D([], [], marker="^", ls="", color=INK_2, markersize=7, label=f"slow candidate ({rule_img} images)"),
        plt.Line2D([], [], marker="o", ls="", color=LOCAL, markersize=6, label="local model (no cost per call)"),
        plt.Line2D([], [], marker="o", ls="", markerfacecolor=SURFACE, markeredgecolor=LOCAL,
                   markeredgewidth=1.4, markersize=6, label="local, half-size images (not used by the rules)"),
        plt.Line2D([], [], marker="o", ls="", markerfacecolor="none", markeredgecolor=PICK,
                   markeredgewidth=1.8, markersize=10, label="picked by the rules"),
    ]
    fig.legend(handles=handles, loc="lower left", ncol=3, bbox_to_anchor=(0.01, -0.13),
               fontsize=7.8, columnspacing=1.6, handletextpad=0.4)
    fig.text(0.01, -0.165,
             f"Measured {RUN_DATE}: 50 calls per setting after 2 warm-up calls, each on new frames of the test room "
             "(768×432; half size 384×216). Time per call = from sending the request until the complete answer "
             "arrived.\nAPI: OpenRouter, one provider pinned, network included; cost as reported by OpenRouter, "
             f"{config['run']['eur_usd']} $/€. Local: MLX, 4-bit weights, on an Apple M4 with 16 GB, while the 3D scene "
             "renders at 60 fps.\nRules: fast = highest MMMU-Pro with p90 < 1 s and ≥ 95 % valid answers; slow = "
             f"highest MMMU-Pro with p90 < 10 s and < 0.002 € per call at {rule_img} images. Quality: Artificial "
             "Analysis MMMU-Pro, 2 Dec 2026.\n"
             f"{n_dropped} more local models were dropped after a 5-call smoke test (all ≥ 1.6 s per call or no "
             "valid answer); see e0_latency.",
             fontsize=6.8, color=INK_2, ha="left", va="top")
    for ext in ("png", "pdf"):
        fig.savefig(PLOTS / f"e0_result.{ext}", dpi=200, bbox_inches="tight")
    plt.close(fig)


# ======================================================================================
def latency_figure(rows: list[dict], kept: list[dict], smoke: dict[str, list[dict]],
                   fast: dict | None, slow: dict | None, config: dict, est: dict[str, float]) -> None:
    rules, rule_img = config["rules"], config["roles"]["slow"]["rule_images"]
    by_setting: dict[tuple, list[dict]] = {}
    for c in kept:
        by_setting.setdefault(setting(c), []).append(c)

    def spec(r: dict) -> dict:
        model, provider = split(r["candidate"])
        api = r["backend"] == "openrouter"
        label = f"{model} · {provider}" if api else model
        if r["role"] == "slow":
            label += f" · {r['images']} images"
        if r["image_scale"] != 1.0:
            label += " · half-size images"
        rule_row = "passes_rules" in r
        return {"label": label, "mmmu": r["mmmu_pro"], "color": color_of(r),
                "calls": by_setting[(r["candidate"], r["kind"], r["images"], r["image_scale"])],
                "median": r["latency_median_s"], "p90": r["latency_p90_s"], "valid": r["valid_rate"],
                "cost": f"{1000 * r['cost_eur_per_call']:.2f}" if api else "0",
                "passes": ("yes" if r["passes_rules"] else "no") if rule_row else "–",
                "picked": r is fast or r is slow,
                "est": est.get(r["candidate"]) if api and (r["role"] == "fast" or r["images"] == rule_img) else None}

    api_fast = sorted([r for r in rows if r["backend"] == "openrouter" and r["role"] == "fast"
                       and r["kind"] == "single"], key=lambda r: (-r["mmmu_pro"], r["latency_p90_s"]))
    local = sorted([r for r in rows if r["backend"] == "mlx" and r["kind"] == "single"],
                   key=lambda r: (-r["mmmu_pro"], -r["image_scale"]))
    api_slow = sorted([r for r in rows if r["role"] == "slow"], key=lambda r: (-r["mmmu_pro"], -r["images"]))
    smoke_specs = []
    for name, cs in sorted(smoke.items(), key=lambda kv: -kv[1][0]["mmmu_pro"]):
        lat = [c["latency_s"] for c in cs if c["ok"]]
        smoke_specs.append({"label": name, "mmmu": cs[0]["mmmu_pro"], "color": LOCAL, "calls": cs,
                            "median": statistics.median(lat), "p90": None,
                            "valid": sum(c["valid"] for c in cs) / len(cs), "cost": "0",
                            "passes": "dropped", "picked": False, "est": None})
    groups = [
        ("Fast candidates · API · 3 images", [spec(r) for r in api_fast]),
        ("Fast candidates · local on the laptop · 3 images", [spec(r) for r in local]),
        ("Local · dropped after the smoke test", smoke_specs),
        ("Slow candidates · API · 3 and 10 images", [spec(r) for r in api_slow]),
    ]
    headers, specs, y = [], [], 0.0
    for title, members in groups:
        headers.append((y, title))
        for s in members:
            y += 1
            s["y"] = y
            specs.append(s)
        y += 1.6

    fig, ax = plt.subplots(figsize=(11.5, 0.26 * y + 1.6))
    fig.subplots_adjust(left=0.27, right=0.655, top=0.93, bottom=0.08)
    rng = random.Random(0)
    for s in specs:
        yy = s["y"]
        ok = [c for c in s["calls"] if c["ok"]]
        good = [c["latency_s"] for c in ok if c["valid"]]
        bad = [c["latency_s"] for c in ok if not c["valid"]]
        ax.scatter(good, [yy + rng.uniform(-0.2, 0.2) for _ in good], s=13, color=s["color"],
                   edgecolors="none", alpha=0.9, zorder=3)
        ax.scatter(bad, [yy + rng.uniform(-0.2, 0.2) for _ in bad], s=15, marker="x", color=INK_2,
                   linewidths=0.8, zorder=3)
        ax.plot([s["median"]] * 2, [yy - 0.32, yy + 0.32], color=INK_2, lw=1.0, zorder=4)
        if s["p90"] is not None:
            ax.plot([s["p90"]] * 2, [yy - 0.36, yy + 0.36], color=INK, lw=2.2, zorder=4)
        if s["picked"]:
            ax.scatter(s["p90"], yy, s=150, facecolors="none", edgecolors=PICK, linewidths=1.8, zorder=5)
        if s["est"] is not None:
            ax.scatter(s["est"], yy, s=26, marker="D", facecolors=SURFACE, edgecolors=INK, linewidths=1.0, zorder=5)

    top = -1.0
    for x, text in ((rules["fast_p90_s"], "fast: p90 < 1 s"), (rules["slow_p90_s"], "slow: p90 < 10 s")):
        ax.axvline(x, color=INK, linewidth=1.0, zorder=1)
        ax.text(x, top, f" {text}", fontsize=7.8, color=INK, va="bottom")
    ax.set_yticks([s["y"] for s in specs])
    ax.set_yticklabels([s["label"] for s in specs], fontsize=7.8, color=INK)
    for lbl, s in zip(ax.get_yticklabels(), specs):
        if s["picked"]:
            lbl.set_fontweight("bold")
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="y", visible=False)
    ax.set_ylim(y - 1.0, top)
    log_axis(ax, [0.5, 1, 2, 5, 10, 20, 50], 0.38, 60)
    ax.set_xlabel("Time per call, s (log); one dot per call")
    fig.text(0.012, 0.985, f"E0: every measured call, one row per setting ({RUN_DATE})", fontsize=10,
             color=INK, ha="left", va="bottom")

    # group headers on the left, the numbers per row as a small table on the right
    left = blended_transform_factory(fig.transFigure, ax.transData)
    right = blended_transform_factory(ax.transAxes, ax.transData)
    for hy, title in headers:
        ax.text(0.012, hy, title, transform=left, fontsize=8.2, fontweight="bold", color=INK, va="center",
                clip_on=False)
    cols = [(1.07, "MMMU-Pro"), (1.21, "valid"), (1.34, "p90"), (1.50, "€ / 1000\ncalls"), (1.66, "passes\nrule")]
    for cx, title in cols:
        ax.text(cx, headers[0][0], title, transform=right, fontsize=7.4, color=INK_2, ha="center",
                va="center", clip_on=False, linespacing=1.1)
    for s in specs:
        values = [f"{s['mmmu']:.1f}", f"{s['valid']:.0%}", "–" if s["p90"] is None else f"{s['p90']:.2f} s",
                  s["cost"], s["passes"]]
        for (cx, _), v in zip(cols, values):
            ax.text(cx, s["y"], v, transform=right, fontsize=7.6, ha="center", va="center", clip_on=False,
                    color=INK, fontweight="bold" if (v == "yes" and s["picked"]) else "normal")

    handles = [plt.Line2D([], [], marker="s", ls="", color=c, markersize=7, label=f"API, {t} per call")
               for c, t in zip(TIER_COLORS, TIER_LABELS)]
    handles += [
        plt.Line2D([], [], marker="s", ls="", color=LOCAL, markersize=7, label="local (no cost per call)"),
        plt.Line2D([], [], marker="x", ls="", color=INK_2, markersize=6, markeredgewidth=1.0,
                   label="invalid answer"),
        plt.Line2D([], [], color=INK_2, lw=1.0, label="median"),
        plt.Line2D([], [], color=INK, lw=2.2, label="p90 (used by the rules)"),
        plt.Line2D([], [], marker="D", ls="", markerfacecolor=SURFACE, markeredgecolor=INK, markersize=5,
                   label="pre-selection estimate"),
        plt.Line2D([], [], marker="o", ls="", markerfacecolor="none", markeredgecolor=PICK,
                   markeredgewidth=1.8, markersize=10, label="picked by the rules"),
    ]
    fig.legend(handles=handles, loc="upper left", ncol=5, bbox_to_anchor=(0.01, 0.0),
               fontsize=7.6, columnspacing=1.3, handletextpad=0.4)
    fig.text(0.01, -0.075,
             "One dot per measured call: 50 per setting after 2 warm-up calls (smoke test: 5 calls without the 3D "
             "scene rendering, so no p90). Time per call = from sending the request until the complete answer "
             "arrived.\nValid = one JSON object of the right shape. Pre-selection estimate = public data used to "
             "choose the candidates (OpenRouter median time to first token + answer, Artificial Analysis thinking "
             "time),\nassuming 2,350 input tokens for a fast call and 6,500 for a slow call; measured were "
             "1,200–1,650 (3 images) and 3,900–4,600 (10 images). Cost = OpenRouter's reported cost, "
             f"{config['run']['eur_usd']} $/€.",
             fontsize=6.8, color=INK_2, ha="left", va="top")
    for ext in ("png", "pdf"):
        fig.savefig(PLOTS / f"e0_latency.{ext}", dpi=200, bbox_inches="tight")
    plt.close(fig)


# ======================================================================================
def main() -> None:
    config = tomllib.loads((ROOT / "config.toml").read_text())
    calls = load_calls(sorted(p for p in (ROOT / "runs").iterdir() if p.is_dir()))
    kept = drop_smoke_tests(calls, MIN_CALLS, verbose=False)
    rows = summarize(kept, config["run"]["eur_usd"])
    with contextlib.redirect_stdout(io.StringIO()):
        fast, slow = pick(rows, config)
    # local candidates without a full run: their latest full-size smoke test
    measured = {r["candidate"] for r in rows}
    smoke: dict[str, list[dict]] = {}
    for c in calls:
        if c["backend"] == "mlx" and c["candidate"] not in measured and c.get("image_scale", 1.0) == 1.0:
            if c["candidate"] not in smoke or c["run_dir"] > smoke[c["candidate"]][0]["run_dir"]:
                smoke[c["candidate"]] = [x for x in calls if x["run_dir"] == c["run_dir"]
                                         and x["candidate"] == c["candidate"] and x.get("image_scale", 1.0) == 1.0]
    PLOTS.mkdir(exist_ok=True)
    result_figure(rows, fast, slow, config, len(smoke))
    latency_figure(rows, kept, smoke, fast, slow, config, estimates())
    print(f"fast pick: {fast['candidate'] if fast else 'none'} | slow pick: {slow['candidate'] if slow else 'none'}")
    print(f"wrote {PLOTS / 'e0_result.png'} (+ .pdf) and {PLOTS / 'e0_latency.png'} (+ .pdf)")


if __name__ == "__main__":
    main()
