"""E0 pre-selection: which VLMs enter the E0 measurement as fast and slow candidates.

Two figures:

  plots/api_selection.{png,pdf}
      All API models in one plot: MMMU-Pro (Artificial Analysis, AA) vs. estimated time per
      call (log), colour = estimated cost per call (four tiers).
      - Non-reasoning variants (circles) are timed and priced as a FAST call on OpenRouter:
        median time to first token + FAST_OUT_TOKENS at the provider's median speed,
        FAST_IN_TOKENS in. A model appears once per cost tier: its fastest provider there.
      - Reasoning variants (triangles) are timed and priced as a SLOW call: AA time to first
        answer token + SLOW_OUT_TOKENS / AA speed (OpenRouter's first token would be a
        thinking token, which hides the thinking time), price of the cheapest non-flex
        OpenRouter provider, or AA's list price if OpenRouter does not serve the model.
      - One step line per budget: the Pareto front of all points within that budget.
      Fast picks: front points under 1 s, for every budget below the cap. Slow picks: for every budget below the cap, the best model
      under 10 s that beats the best fast pick, plus as fallback the next faster slow model
      on the same front (in case the pick's measured p90 misses 10 s).

  plots/local_selection.{png,pdf}
      Open models that fit on the 16 GB Mac: MMMU-Pro vs. active parameters. No public
      latency exists for them; fewer active parameters = faster decoding.

Writes data/api_candidates.csv and data/local_candidates.csv.

All rules and token assumptions are the constants below. The final fast/slow pick comes
from the E0 measurement on our own setup, not from these plots.

Run from the repository root:
    uv run --no-project --with matplotlib python E0/scripts/plot_selection.py
"""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.gridspec import GridSpec  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "aa_models_2026-12-02.csv"
OR_DATA = ROOT / "data" / "openrouter_2026-12-02.csv"
AA_DATE = "2 Dec 2026"

# ---- assumptions (replace with measured values after the E0 pilot) -------------------
EUR_USD = 1.15            # exchange rate, assumption
FRAME_TOKENS = 450        # one 768x432 frame; own bench 7 Nov: Gemma ~266 per image at any
                          # size, GPT-6.1 Terra ~1,100 at 1280 px -> ~400 at 768x432
FAST_IN_TOKENS = 3 * FRAME_TOKENS + 1_000   # newest frame + frames of the last two calls + text
FAST_OUT_TOKENS = 60      # JSON with up to four actions and a help flag
SLOW_IN_TOKENS = 10 * FRAME_TOKENS + 2_000  # up to 10 frames + prompt, memory, subgoal
SLOW_OUT_TOKENS = 400     # subgoal + rewritten memory (hidden reasoning tokens NOT included)

# ---- selection rules ------------------------------------------------------------------
FAST_LIMIT_S = 1.0        # proposal: fast model p90 < 1 s (measured in E0; estimate here)
SLOW_LIMIT_S = 10.0       # proposal: slow model p90 < 10 s
CALL_CAP_EUR = 0.002      # proposal: every model call should cost < 0.002 EUR
TIER_EDGES_EUR = [0.0005, 0.001, CALL_CAP_EUR]   # cost tiers: <0.0005, <0.001, <0.002, >=0.002
LOCAL_MAX_TOTAL_B = 14     # 4-bit weights must fit in 16 GB next to the simulation
LOCAL_EXTRA = ["Gemma 4 E4B (Non-reasoning)", "Gemma 4 12B (Non-reasoning)"]  # 2nd family
XMAX = 60.0                # longest time shown in the API plot

# ---- style (dataviz reference palette, light) -----------------------------------------
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#b9b8b2"
GRID = "#e6e5e1"
FRONT = "#2a78d6"
PICK = "#eb6834"      # orange ring: selected for E0
TIER_COLORS = ["#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]  # one blue hue, cheap -> expensive
TIER_LABELS = ["< 0.0005 €", "0.0005 – 0.001 €", "0.001 – 0.002 €", "≥ 0.002 €"]
BUDGET_LABELS = ["< 0.0005 €", "< 0.001 €", "< 0.002 €", "any price"]

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": INK_2, "xtick.color": INK_2,
    "ytick.color": INK_2, "text.color": INK, "font.size": 9, "axes.titlesize": 10,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.6, "legend.frameon": False,
})


# ======================================================================================
def num(x: str):
    return float(x) if x not in ("", None) else None


def load() -> list[dict]:
    rows = []
    for r in csv.DictReader(open(DATA, encoding="utf-8")):
        r = dict(r)
        for k in ("mmmu_pro", "price_in_usd_per_1m", "price_out_usd_per_1m",
                  "output_speed_tok_s", "ttft_s", "ttfat_s", "params_total_b", "params_active_b"):
            r[k] = num(r[k])
        r["is_reasoning"] = r["is_reasoning"] == "True"
        r["is_open_weights"] = r["is_open_weights"] == "True"
        if r["mmmu_pro"] is not None:
            r["mmmu"] = 100 * r["mmmu_pro"]
            rows.append(r)
    return rows


def tier(cost_usd: float) -> int:
    eur = cost_usd / EUR_USD
    for i, edge in enumerate(TIER_EDGES_EUR):
        if eur < edge:
            return i
    return len(TIER_EDGES_EUR)


def pareto(points: list[dict]) -> list[dict]:
    """Points not beaten by another one that is at least as fast and at least as good."""
    front, best = [], -1.0
    for p in sorted(points, key=lambda p: (p["t"], -p["mmmu"])):
        if p["mmmu"] > best:
            front.append(p)
            best = p["mmmu"]
    return front


def short(name: str) -> str:
    return (name.replace(" (Non-reasoning)", "").replace(" 1017", "")
            .replace(", Default Fallback", ""))


def prov(p: dict) -> str:
    return p["provider"].replace(" [by Modular]", "")


def openrouter_endpoints() -> dict[str, list]:
    """Per AA variant: its OpenRouter provider endpoints (speed and price)."""
    eps: dict[str, list] = {}
    for e in csv.DictReader(open(OR_DATA, encoding="utf-8")):
        if e["image_input"] != "True" or e["is_byok_only"] == "True" or e["is_free"] == "True":
            continue
        pin, pout = float(e["price_in_usd_per_1m"]), float(e["price_out_usd_per_1m"])
        if pin + pout <= 0:
            continue
        eps.setdefault(e["aa_name"], []).append({
            "provider": e["provider"], "flex": e["service_tier"] == "flex", "pin": pin, "pout": pout,
            "ttft": float(e["ttft_p50_s"]), "thr": float(e["throughput_p50_tok_s"]),
            "ttft_p90_s": float(e["ttft_p90_s"] or 0) or None})
    return eps


def call(e: dict, in_tokens: int, out_tokens: float) -> tuple[float, float]:
    """Estimated time and cost of one call on endpoint e (median first token + output)."""
    return (e["ttft"] + out_tokens / e["thr"],
            (in_tokens * e["pin"] + out_tokens * e["pout"]) / 1e6)


def thinking_tokens(r: dict, by_name: dict) -> float | None:
    """Thinking tokens of a reasoning variant, from AA: (time to first answer token minus the
    time to first token without thinking) x output speed. The 'without thinking' time is the
    first token of the model's non-reasoning variant, or the variant's own first token if AA
    shows its thinking. None if AA hides the thinking and lists no non-reasoning variant."""
    base_name = r["name"].rsplit(" (", 1)[0]
    nr = by_name.get(base_name + " (Non-reasoning)")
    if nr and nr["ttft_s"]:
        base = nr["ttft_s"]
    elif r["ttft_s"] is not None and r["ttft_s"] < r["ttfat_s"] - 0.05:
        base = r["ttft_s"]
    else:
        return None
    return max(0.0, (r["ttfat_s"] - base) * r["output_speed_tok_s"])


# ======================================================================================
def fast_points(rows: list[dict]) -> list[dict]:
    """Non-reasoning variants as a fast call: per cost tier, the fastest provider in it."""
    by_name = {r["name"]: r for r in rows if not r["is_reasoning"]}
    pts = []
    for name, lst in openrouter_endpoints().items():
        if name not in by_name:
            continue
        for b in per_tier_fastest(lst, FAST_IN_TOKENS, FAST_OUT_TOKENS):
            pts.append({**by_name[name], "role": "fast call", "t": b["t"], "cost": b["cost"],
                        "tier": tier(b["cost"]), "provider": b["provider"], "think": 0.0,
                        "ttft_p90_s": b["ttft_p90_s"], "source": "OpenRouter"})
    return pts


def per_tier_fastest(lst: list[dict], in_tokens: int, out_tokens: float) -> list[dict]:
    """For each cost tier: the fastest endpoint whose call costs no more than that tier."""
    timed = [{**e, "t": call(e, in_tokens, out_tokens)[0], "cost": call(e, in_tokens, out_tokens)[1]}
             for e in lst]
    chosen = {}
    for k in range(len(TIER_COLORS)):
        within = [e for e in timed if tier(e["cost"]) <= k]
        if within:
            b = min(within, key=lambda e: e["t"])
            chosen[(b["provider"], round(b["t"], 4), round(b["cost"], 7))] = b
    return list(chosen.values())


def slow_points(rows: list[dict]) -> list[dict]:
    """Reasoning variants as a slow call. Thinking tokens come from AA (they depend on the
    reasoning effort); speed and price from each OpenRouter provider, so a fast provider
    also shortens the thinking. A variant appears once per cost tier (its fastest provider
    there). Without a thinking estimate or OpenRouter data: AA time, unpriced thinking."""
    by_name = {r["name"]: r for r in rows}
    eps = openrouter_endpoints()
    pts = []
    for r in rows:
        if not r["is_reasoning"] or r["ttfat_s"] is None or not r["output_speed_tok_s"]:
            continue
        think = thinking_tokens(r, by_name)
        lst = eps.get(r["name"], [])
        if lst and think is not None:
            for b in per_tier_fastest(lst, SLOW_IN_TOKENS, think + SLOW_OUT_TOKENS):
                pts.append({**r, "role": "slow call", "t": b["t"], "cost": b["cost"],
                            "tier": tier(b["cost"]), "provider": b["provider"], "think": think,
                            "ttft_p90_s": None, "source": "OpenRouter speed + price, AA thinking"})
            continue
        t = r["ttfat_s"] + SLOW_OUT_TOKENS / r["output_speed_tok_s"]
        std = [e for e in lst if not e["flex"]]  # flex queues requests; AA's time excludes that
        if std:
            b = min(std, key=lambda e: call(e, SLOW_IN_TOKENS, SLOW_OUT_TOKENS)[1])
            cost, provider = call(b, SLOW_IN_TOKENS, SLOW_OUT_TOKENS)[1], b["provider"]
        elif r["price_in_usd_per_1m"] is not None and r["price_out_usd_per_1m"] is not None:
            cost = (SLOW_IN_TOKENS * r["price_in_usd_per_1m"]
                    + SLOW_OUT_TOKENS * r["price_out_usd_per_1m"]) / 1e6
            provider = "AA list price"
        else:
            continue
        if cost <= 0:
            continue
        pts.append({**r, "role": "slow call", "t": t, "cost": cost, "tier": tier(cost),
                    "provider": provider, "think": None, "ttft_p90_s": None,
                    "source": "AA time, thinking not priced"})
    return pts


def local_points(rows: list[dict]) -> list[dict]:
    names = {r["name"] for r in rows}
    local = []
    for r in rows:
        if not r["is_open_weights"] or r["params_active_b"] is None:
            continue
        total = r["params_total_b"] or r["params_active_b"] * 2  # E-models: ~2x effective
        if total > LOCAL_MAX_TOTAL_B:
            continue
        if "(Reasoning)" in r["name"] and r["name"].replace("(Reasoning)", "(Non-reasoning)") in names:
            continue  # keep the non-reasoning variant only
        local.append({**r, "a": r["params_active_b"]})
    front, best = [], -1.0
    for p in sorted(local, key=lambda p: (p["a"], -p["mmmu"])):
        if p["mmmu"] > best:
            front.append(p)
            best = p["mmmu"]
    for p in local:
        p["on_front"] = p in front
        p["selected"] = p["on_front"] or p["name"] in LOCAL_EXTRA
    return local


# ======================================================================================
def select(fast: list[dict], slow: list[dict], local: list[dict]):
    allpts = fast + slow
    fronts = [pareto([p for p in allpts if p["tier"] <= k]) for k in range(len(TIER_COLORS))]
    for p in allpts:
        p["front_budgets"] = [BUDGET_LABELS[k] for k, f in enumerate(fronts) if p in f]
        p["sel_fast"] = p["sel_slow"] = p["fallback"] = p["twin"] = False
    # fast: front points under 1 s, for every budget below the cap
    for k in range(len(TIER_EDGES_EUR)):
        for p in fronts[k]:
            if p["role"] == "fast call" and p["t"] < FAST_LIMIT_S:
                p["sel_fast"] = True
    # (no API "twins" of local models: Qwen3.5 9B via API was slower, worse and not cheaper
    # than the other API picks, so it is measured locally only; Leon, 2 Dec 2026)
    for p in local:
        p["twin"] = False
    best_fast = max([p["mmmu"] for p in fast if p["sel_fast"]]
                    + [p["mmmu"] for p in local if p["selected"]])
    # slow: per budget below the cap, the best model under 10 s that beats the best fast pick
    cand = [p for p in slow if p["t"] < SLOW_LIMIT_S and p["mmmu"] > best_fast]
    for k in range(len(TIER_EDGES_EUR)):
        within = [p for p in cand if p["tier"] <= k]
        if not within:
            continue
        pick = max(within, key=lambda p: (p["mmmu"], -p["cost"]))
        pick["sel_slow"] = True
        # fallback: the next faster slow model on the same front, in case the pick's measured
        # p90 misses 10 s (the estimate is a median)
        faster = [p for p in fronts[k] if p["role"] == "slow call" and p["t"] < pick["t"]
                  and p["mmmu"] > best_fast and p["name"] != pick["name"]]
        if faster:
            max(faster, key=lambda p: p["t"])["fallback"] = True
    for p in slow:
        p["fallback"] = p["fallback"] and not p["sel_slow"]
    # one provider per slow model: the cheapest of its selected points (E0 pins one provider)
    for flag in ("sel_slow", "fallback"):
        for name in {p["name"] for p in slow if p[flag]}:
            same = [p for p in slow if p["name"] == name and p[flag]]
            keep = min(same, key=lambda p: p["cost"])
            for p in same:
                p[flag] = p is keep
    return fronts, best_fast


# ======================================================================================
def draw_points(a, allpts, fronts, xmax, small=False):
    k_size = 0.85 if small else 1.0
    for k in reversed(range(len(TIER_COLORS))):
        f = [p for p in fronts[k] if p["t"] <= xmax]
        a.step([p["t"] for p in f], [p["mmmu"] for p in f], where="post", color=TIER_COLORS[k],
               linewidth=1.6, zorder=2, alpha=0.9)
    for role, marker in (("fast call", "o"), ("slow call", "^")):
        for k in range(len(TIER_COLORS)):
            pts = [p for p in allpts if p["role"] == role and p["tier"] == k and p["t"] <= xmax]
            a.scatter([p["t"] for p in pts], [p["mmmu"] for p in pts], s=34 * k_size, marker=marker,
                      color=TIER_COLORS[k], edgecolors=SURFACE, linewidths=0.8, zorder=3)
    sel = [p for p in allpts if (p["sel_fast"] or p["sel_slow"]) and p["t"] <= xmax]
    a.scatter([p["t"] for p in sel], [p["mmmu"] for p in sel], s=130 * k_size, facecolors="none",
              edgecolors=PICK, linewidths=1.8, zorder=4)
    fb = [p for p in allpts if p["fallback"] and p["t"] <= xmax]
    a.scatter([p["t"] for p in fb], [p["mmmu"] for p in fb], s=130 * k_size, facecolors="none",
              edgecolors=PICK, linewidths=1.4, linestyles=(0, (2, 2)), zorder=4)


def api_figure(fast, slow, fronts, best_fast):
    allpts = fast + slow
    fig = plt.figure(figsize=(11.5, 6.4))
    gs = GridSpec(2, 2, figure=fig, width_ratios=[2.3, 1], height_ratios=[1.05, 1],
                  wspace=0.12, hspace=0.32)
    ax = fig.add_subplot(gs[:, 0])
    az = fig.add_subplot(gs[0, 1])
    key = fig.add_subplot(gs[1, 1])
    key.axis("off")

    # --- main panel
    draw_points(ax, allpts, fronts, XMAX)
    for x, text in ((FAST_LIMIT_S, "fast: p90 < 1 s"), (SLOW_LIMIT_S, "slow: p90 < 10 s")):
        ax.axvline(x, color=INK, linewidth=1.0, zorder=1)
        ax.text(x, 91.5, f" {text}", fontsize=7.8, color=INK, va="top")
    ax.axhline(best_fast, color=INK_2, linewidth=0.8, linestyle=(0, (1, 2)), zorder=1)
    ax.text(XMAX * 0.97, best_fast - 0.6, f"best fast pick ({best_fast:.1f});\nslow picks must be above",
            fontsize=7, color=INK_2, ha="right", va="top")
    slow_sel = sorted([p for p in slow if p["sel_slow"] or p["fallback"]], key=lambda p: p["t"])
    for i, p in enumerate(sorted(slow_sel, key=lambda p: -p["mmmu"])):
        tag = " (fallback)" if p["fallback"] else ""
        # labels sit in the empty area left of the slow models, with a leader line
        ax.annotate(f'{short(p["name"])}{tag}', (p["t"], p["mmmu"]), xytext=(1.3, 88 - 4 * i),
                    textcoords="data", fontsize=7.8, color=INK, ha="left", va="center",
                    arrowprops=dict(arrowstyle="-", color=INK_2, lw=0.6, shrinkB=6))
    zx0, zx1, zy0, zy1 = 0.38, 0.85, 66.0, 72.2
    ax.add_patch(Rectangle((zx0, zy0), zx1 - zx0, zy1 - zy0, fill=False, edgecolor=INK_2,
                           linewidth=0.7, zorder=5))
    ax.text(zx0, zy0 - 0.8, "zoom →", fontsize=7, color=INK_2, va="top")
    ax.set_xscale("log")
    ax.set_xticks([0.2, 0.5, 1, 2, 5, 10, 20, 50])
    ax.set_xticklabels(["0.2", "0.5", "1", "2", "5", "10", "20", "50"])
    ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.set_xlim(0.18, XMAX)
    ax.set_ylim(20, 92)
    ax.set_xlabel("Estimated time per call, s (log)")
    ax.set_ylabel("MMMU-Pro, % (Artificial Analysis)")
    ax.set_title("API models: quality vs. time per call, colour = cost per call", loc="left", color=INK)
    n_hidden = sum(p["t"] > XMAX for p in allpts)
    ax.text(0.99, 0.015, f"{n_hidden} slower model variants (> {XMAX:g} s) not shown",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=7, color=INK_2)

    # --- zoom panel: the fast picks, numbered
    draw_points(az, allpts, fronts, XMAX, small=True)
    az.axvline(FAST_LIMIT_S, color=INK, linewidth=1.0)
    az.set_xscale("log")
    az.set_xlim(zx0, zx1)
    az.set_ylim(zy0, zy1)
    az.set_xticks([0.4, 0.5, 0.6, 0.7, 0.8])
    az.set_xticklabels(["0.4", "0.5", "0.6", "0.7", "0.8"], fontsize=7)
    az.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    az.tick_params(axis="y", labelsize=7)
    az.set_title("Zoom: fast picks", loc="left", color=INK, fontsize=9)
    fast_sel = sorted([p for p in fast if p["sel_fast"]], key=lambda p: p["t"])
    lines = []
    for n, p in enumerate(fast_sel, 1):
        up = p["mmmu"] >= 69.5 or n % 2
        az.annotate(str(n), (p["t"], p["mmmu"]), xytext=(0, 8 if up else -9),
                    textcoords="offset points", fontsize=7.5, fontweight="bold", color=INK,
                    ha="center", va="bottom" if up else "top")
        extra = ", also local" if p["twin"] else ""
        lines.append(f'{n}  {short(p["name"])} · {prov(p)}{extra}\n'
                     f'    {p["t"]:.2f} s · MMMU-Pro {p["mmmu"]:.1f} · ${p["cost"]:.4f}/call')
    slow_lines = []
    for p in slow_sel:
        tag = ", fallback" if p["fallback"] else ""
        slow_lines.append(f'•  {short(p["name"])} · {prov(p)}{tag}\n'
                          f'    {p["t"]:.1f} s · MMMU-Pro {p["mmmu"]:.1f} · ${p["cost"]:.4f}/call')
    key.text(0.0, 1.0, "Fast picks (fast call, zoom numbers)\n" + "\n".join(lines)
             + "\n\nSlow picks (slow call)\n" + "\n".join(slow_lines),
             transform=key.transAxes, fontsize=7.2, color=INK, va="top", ha="left", linespacing=1.35)

    # --- legend + footnote
    handles = [plt.Line2D([], [], marker="s", ls="", color=c, markersize=8, label=f"{l} per call")
               for c, l in zip(TIER_COLORS, TIER_LABELS)]
    handles += [
        plt.Line2D([], [], marker="o", ls="", color=INK_2, markersize=6,
                   label=f"non-reasoning, as fast call ({FAST_OUT_TOKENS} tokens out)"),
        plt.Line2D([], [], marker="^", ls="", color=INK_2, markersize=7,
                   label=f"reasoning, as slow call ({SLOW_OUT_TOKENS} tokens out)"),
        plt.Line2D([], [], color=TIER_COLORS[1], lw=1.6,
                   label="Pareto front within a budget (line colour = budget)"),
        plt.Line2D([], [], marker="o", ls="", markerfacecolor="none", markeredgecolor=PICK,
                   markeredgewidth=1.8, markersize=10, label="selected for E0 (dashed: fallback)"),
    ]
    fig.legend(handles=handles, loc="lower left", ncol=4, bbox_to_anchor=(0.01, -0.13),
               fontsize=7.8, columnspacing=1.4, handletextpad=0.4)
    fig.text(0.01, -0.165,
             f"Quality: Artificial Analysis MMMU-Pro, {AA_DATE}. Fast call: {FAST_IN_TOKENS:,} tokens in, OpenRouter "
             "median time to first token + answer at the provider's median speed (last week, mostly text traffic);\n"
             "a model appears once per cost tier (its fastest provider there). Slow call: "
             f"{SLOW_IN_TOKENS:,} tokens in; thinking tokens per reasoning effort from AA, then first token + thinking + "
             f"{SLOW_OUT_TOKENS} tokens\nat each OpenRouter provider's speed and price (thinking included in the cost). "
             "If AA hides the thinking or OpenRouter lacks the model: AA time, thinking not priced. "
             f"{EUR_USD} $/€ assumed.\nNon-reasoning models not on OpenRouter are left out (no reliable speed).",
             fontsize=6.8, color=INK_2, ha="left", va="top")
    for ext in ("png", "pdf"):
        fig.savefig(ROOT / "plots" / f"api_selection.{ext}", dpi=200, bbox_inches="tight")
    plt.close(fig)


def local_figure(local):
    fig, bx = plt.subplots(figsize=(7.2, 4.6))
    ring = lambda pts, color, size: bx.scatter([p["a"] for p in pts], [p["mmmu"] for p in pts],  # noqa: E731
                                               s=size, color=color, edgecolors=SURFACE,
                                               linewidths=1.2, zorder=3)
    front = sorted([p for p in local if p["on_front"]], key=lambda p: p["a"])
    ring(local, MUTED, 26)
    bx.step([p["a"] for p in front], [p["mmmu"] for p in front], where="post", color=FRONT,
            linewidth=2, zorder=2)
    ring(front, FRONT, 46)
    sel = [p for p in local if p["selected"]]
    bx.scatter([p["a"] for p in sel], [p["mmmu"] for p in sel], s=130, facecolors="none",
               edgecolors=PICK, linewidths=1.8, zorder=4)
    offsets = {"Gemma 4 E4B": (7, -8, "left"), "Gemma 4 12B": (-7, -10, "right"),
               "Qwen3.5 9B": (-7, 8, "right"), "Qwen3.5 4B": (-7, 8, "right"),
               "LFM3-VL-2B": (7, -9, "left"), "MiniCPM-V 4.6 1.3B": (7, -9, "left"),
               "Qwen3.5 0.8B": (7, -7, "left")}
    for p in sel:
        s = (short(p["name"]) + (" (reasoning)" if p["is_reasoning"] else "")
             + (", also API" if p["twin"] else ""))
        dx, dy, ha = offsets.get(short(p["name"]), (7, 0, "left"))
        bx.annotate(s, (p["a"], p["mmmu"]), xytext=(dx, dy), textcoords="offset points",
                    fontsize=7.8, color=INK, ha=ha, va="center")
    bx.set_xscale("log")
    bx.set_xticks([1, 2, 4, 8, 12])
    bx.set_xticklabels(["1", "2", "4", "8", "12"])
    bx.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    bx.set_xlim(0.6, 16)
    bx.set_ylim(20, 75)
    bx.set_xlabel("Active parameters, billions (log)")
    bx.set_ylabel("MMMU-Pro, % (Artificial Analysis)")
    bx.set_title(f"Local models (open, ≤ {LOCAL_MAX_TOTAL_B}B, MLX on the 16 GB Mac): quality vs. size",
                 loc="left", color=INK)
    handles = [
        plt.Line2D([], [], marker="o", ls="", color=MUTED, markersize=5, label="model"),
        plt.Line2D([], [], color=FRONT, marker="o", markersize=5, lw=2, label="Pareto front"),
        plt.Line2D([], [], marker="o", ls="", markerfacecolor="none", markeredgecolor=PICK,
                   markeredgewidth=1.8, markersize=10, label="selected for E0"),
    ]
    bx.legend(handles=handles, loc="lower right", fontsize=8)
    fig.text(0.01, -0.02,
             f"Quality: Artificial Analysis MMMU-Pro, {AA_DATE}. No public latency exists for these models "
             "(not on OpenRouter, except Qwen3.5 9B); fewer active\nparameters decode faster. "
             "Selected: the whole front (if larger models miss 1 s on the Mac, a small one wins) "
             "plus Gemma 4 E4B and 12B as a second family.\nGemma E-models plotted at their effective size.",
             fontsize=7, color=INK_2, ha="left", va="top")
    for ext in ("png", "pdf"):
        fig.savefig(ROOT / "plots" / f"local_selection.{ext}", dpi=200, bbox_inches="tight")
    plt.close(fig)


def write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 5) if isinstance(v, float) else v) for k, v in r.items()})


if __name__ == "__main__":
    rows = load()
    fast, slow, local = fast_points(rows), slow_points(rows), local_points(rows)
    fronts, best_fast = select(fast, slow, local)
    api_figure(fast, slow, fronts, best_fast)
    local_figure(local)

    api_rows = []
    for p in sorted(fast + slow, key=lambda p: (p["role"], p["t"])):
        api_rows.append({**p, "est_time_s": p["t"], "est_cost_usd": p["cost"],
                         "est_cost_eur": p["cost"] / EUR_USD, "cost_tier": TIER_LABELS[p["tier"]],
                         "think_tokens": None if p["think"] is None else round(p["think"]),
                         "mmmu_pro": p["mmmu"], "front_budgets": "; ".join(p["front_budgets"])})
    write_csv(ROOT / "data" / "api_candidates.csv", api_rows,
              ["role", "name", "provider", "source", "mmmu_pro", "est_time_s", "ttft_p90_s",
               "est_cost_usd", "est_cost_eur", "cost_tier", "front_budgets", "sel_fast", "twin",
               "sel_slow", "fallback", "think_tokens", "aa_url"])
    write_csv(ROOT / "data" / "local_candidates.csv",
              [{**p, "mmmu_pro": p["mmmu"], "active_b": p["a"]} for p in sorted(local, key=lambda p: p["a"])],
              ["name", "mmmu_pro", "active_b", "params_total_b", "is_reasoning", "on_front", "selected",
               "twin", "aa_url"])

    print("FAST picks (API):")
    for p in sorted(fast, key=lambda p: p["t"]):
        if p["sel_fast"]:
            print(f'  {p["name"]} [{p["provider"]}] {p["mmmu"]:.1f}, {p["t"]:.2f} s, '
                  f'${p["cost"]:.5f}/call ({TIER_LABELS[p["tier"]]}){" twin" if p["twin"] else ""}')
    print("FAST picks (local):", [short(p["name"]) for p in local if p["selected"]])
    print(f"best fast: {best_fast:.1f}")
    print("SLOW picks:")
    for p in slow:
        if p["sel_slow"] or p["fallback"]:
            print(f'  {p["name"]} [{p["provider"]}] {p["mmmu"]:.1f}, {p["t"]:.1f} s, '
                  f'${p["cost"]:.5f}/call ({TIER_LABELS[p["tier"]]}){" FALLBACK" if p["fallback"] else ""}, think {p["think"]}')
