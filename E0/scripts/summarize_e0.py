"""Summarise the E0 runs and pick the fast and the slow model by the proposal's rules.

Reads runs/*/calls.jsonl (warm-up calls are left out; a setting with fewer than --min-calls
measured calls in a run, e.g. a smoke test, is skipped for that run) and writes:
  results/summary.csv   one row per setting (candidate x prompt x number of images x image size)
  results/summary.md    the same as tables, the image-count comparison, and the picks
The figures for the report are made by scripts/plot_results.py.

Rules (config.toml [rules]):
  fast = highest MMMU-Pro among fast candidates with p90 < 1 s and >= 95 % valid answers
  slow = highest MMMU-Pro among models measured as slow worker (at rule_images) with p90 < 10 s
         and a mean cost per call < 0.002 EUR

Run from E0/:
    uv run python scripts/summarize_e0.py                 # all runs
    uv run python scripts/summarize_e0.py runs/<run id>   # selected runs
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import tomllib
from pathlib import Path

E0 = Path(__file__).resolve().parents[1]
OUT = E0 / "results"


def p90(xs: list[float]) -> float:
    return statistics.quantiles(xs, n=10, method="inclusive")[-1] if len(xs) > 1 else xs[0]


def load_calls(run_dirs: list[Path]) -> list[dict]:
    """All measured (non-warm-up) calls of the given runs, each tagged with its run folder."""
    calls = []
    for d in run_dirs:
        f = d / "calls.jsonl"
        if f.exists():
            calls += [{**json.loads(line), "run_dir": d.name} for line in f.read_text().splitlines() if line.strip()]
    return [c for c in calls if not c["warmup"]]


def setting(c: dict) -> tuple:
    return c["candidate"], c["kind"], c["images"], c.get("image_scale", 1.0)


def drop_smoke_tests(calls: list[dict], min_calls: int, verbose: bool = True) -> list[dict]:
    """Drop, run by run, every setting with fewer than min_calls measured calls, so the few
    calls of a smoke test (maybe without render load) never mix with a full run."""
    per_run: dict[tuple, int] = {}
    for c in calls:
        per_run[(c["run_dir"], *setting(c))] = per_run.get((c["run_dir"], *setting(c)), 0) + 1
    if verbose:
        for (run, name, kind, images, scale), n in sorted(per_run.items()):
            if n < min_calls:
                print(f"skipped {name} [{kind}, {images} img, scale {scale:g}] in {run}: only {n} measured calls")
    return [c for c in calls if per_run[(c["run_dir"], *setting(c))] >= min_calls]


def summarize(calls: list[dict], eur_usd: float) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for c in calls:
        groups.setdefault(setting(c), []).append(c)
    rows = []
    for (name, kind, images, scale), cs in groups.items():
        ok = [c for c in cs if c["ok"]]
        lat = [c["latency_s"] for c in ok]
        mean = lambda k: statistics.fmean([c[k] for c in ok if c.get(k) is not None]) if any(c.get(k) is not None for c in ok) else None  # noqa: E731
        cost_usd = mean("cost_usd") or 0.0
        first = cs[0]
        rows.append({
            "candidate": name, "role": first["role"], "backend": first["backend"], "kind": kind, "images": images,
            "image_scale": scale,
            "mmmu_pro": first["mmmu_pro"], "calls": len(cs), "failed": len(cs) - len(ok),
            "valid_rate": sum(c["valid"] for c in cs) / len(cs),
            "latency_mean_s": statistics.fmean(lat) if lat else None,
            "latency_median_s": statistics.median(lat) if lat else None,
            "latency_p90_s": p90(lat) if lat else None,
            "prompt_tokens": mean("prompt_tokens"), "completion_tokens": mean("completion_tokens"),
            "reasoning_tokens": mean("reasoning_tokens"),
            "cost_usd_per_call": cost_usd, "cost_eur_per_call": cost_usd / eur_usd,
            "provider_used": sorted({str(c.get("provider_used")) for c in ok if c.get("provider_used")}),
        })
    return sorted(rows, key=lambda r: (r["role"], -r["mmmu_pro"], r["images"], -r["image_scale"]))


def pick(rows: list[dict], config: dict) -> tuple[dict | None, dict | None]:
    r = config["rules"]
    full = [x for x in rows if x["image_scale"] == 1.0]   # the rules use full-size frames
    fast_rows = [x for x in full if x["role"] == "fast" and x["kind"] == config["roles"]["fast"]["prompt"]]
    # every model measured as slow worker counts, also a fast candidate called with --as-role slow
    slow_rows = [x for x in full if x["kind"] == config["roles"]["slow"]["prompt"]
                 and x["images"] == config["roles"]["slow"]["rule_images"]]
    for x in fast_rows:
        x["passes_rules"] = (x["latency_p90_s"] is not None and x["latency_p90_s"] < r["fast_p90_s"]
                             and x["valid_rate"] >= r["fast_min_valid"])
    for x in slow_rows:
        x["passes_rules"] = (x["latency_p90_s"] is not None and x["latency_p90_s"] < r["slow_p90_s"]
                             and x["cost_eur_per_call"] < r["slow_max_cost_eur"])
    best = lambda xs: max(xs, key=lambda x: (x["mmmu_pro"], -x["latency_p90_s"]), default=None)  # noqa: E731
    return best([x for x in fast_rows if x["passes_rules"]]), best([x for x in slow_rows if x["passes_rules"]])


def fmt(v, nd=2):
    return "–" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def write_md(rows, fast, slow, config) -> None:
    r = config["rules"]
    lines = ["# E0 results", "", "Generated by `scripts/summarize_e0.py` from the logs in `runs/`. "
             "Figures: `plots/e0_result.png`, `plots/e0_latency.png` (`scripts/plot_results.py`).", "",
             "## Picks (proposal rules)", "",
             f"- **Fast model:** {fast['candidate'] if fast else 'none passes'} "
             f"(rule: p90 < {r['fast_p90_s']} s and ≥ {r['fast_min_valid']:.0%} valid answers, then highest MMMU-Pro)",
             f"- **Slow model:** {slow['candidate'] if slow else 'none passes'} "
             f"(rule: p90 < {r['slow_p90_s']} s and < {r['slow_max_cost_eur']} € per call at "
             f"{config['roles']['slow']['rule_images']} images, then highest MMMU-Pro)", "",
             "## All settings", "",
             "| Candidate | Role | Prompt | Images | Scale | MMMU-Pro | Calls | Failed | Valid | Mean s | Median s | p90 s | In tok | Out tok | Think tok | € per call | Passes |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in rows:
        lines.append(f"| {x['candidate']} | {x['role']} | {x['kind']} | {x['images']} | {x['image_scale']:g} | {x['mmmu_pro']} | {x['calls']} | "
                     f"{x['failed']} | {x['valid_rate']:.0%} | {fmt(x['latency_mean_s'])} | {fmt(x['latency_median_s'])} | {fmt(x['latency_p90_s'])} | "
                     f"{fmt(x['prompt_tokens'], 0)} | {fmt(x['completion_tokens'], 0)} | {fmt(x['reasoning_tokens'], 0)} | "
                     f"{x['cost_eur_per_call']:.5f} | {'yes' if x.get('passes_rules') else ('no' if 'passes_rules' in x else '')} |")
    slow_names = sorted({x["candidate"] for x in rows if x["kind"] == "slow"})
    if slow_names:
        lines += ["", "## What the extra images cost (slow-worker prompt)", "",
                  "| Candidate | Images | Mean s | p90 s | € per call | In tok |", "|---|---|---|---|---|---|"]
        for n in slow_names:
            for x in sorted([x for x in rows if x["candidate"] == n and x["kind"] == "slow"], key=lambda x: x["images"]):
                lines.append(f"| {n} | {x['images']} | {fmt(x['latency_mean_s'])} | {fmt(x['latency_p90_s'])} | "
                             f"{x['cost_eur_per_call']:.5f} | {fmt(x['prompt_tokens'], 0)} |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="*", type=Path, help="run directories (default: all in runs/)")
    ap.add_argument("--min-calls", type=int, default=10, help="skip settings with fewer measured calls in a run")
    args = ap.parse_args()
    config = tomllib.loads((E0 / "config.toml").read_text())
    run_dirs = args.runs or sorted(p for p in (E0 / "runs").iterdir() if p.is_dir())
    rows = summarize(drop_smoke_tests(load_calls(run_dirs), args.min_calls), config["run"]["eur_usd"])
    if not rows:
        raise SystemExit("no settings with enough measured calls yet")
    fast, slow = pick(rows, config)
    OUT.mkdir(exist_ok=True)
    with open(OUT / "summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) + ["passes_rules"], extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    write_md(rows, fast, slow, config)
    print(f"fast pick: {fast['candidate'] if fast else 'none'} | slow pick: {slow['candidate'] if slow else 'none'}")
    print(f"wrote {OUT / 'summary.md'} and summary.csv")


if __name__ == "__main__":
    main()
