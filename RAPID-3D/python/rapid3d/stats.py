"""Statistics of a batch: per-episode measures taken from the episode log, and their summary
over the batch (shown in the web app's batch view, stored in batch.json).

- Success rate with a Wilson 95% interval (good for small n and rates near 0 or 1).
- Every numeric measure: n, mean, sd (n-1), median, min, max and a 95% bootstrap interval of
  the mean (2000 resamples, fixed random seed, so the numbers do not change between views).
- Milestones: share of episodes that reached each milestone, time to reach it, and how many
  episodes ended with 0, 1, ... milestones.
- Model calls (agents that log "model_call" events): calls, invalid and failed answers, latency
  (mean, median, p90, max over all calls), images and tokens per call, cost.
- The share of the episode time in which keys were held.
"""

from __future__ import annotations

import math
import random
import statistics

TICK_HZ = 60
STATS_VERSION = 1


def quantile(xs: list[float], q: float) -> float | None:
    """Linear interpolation between order statistics (like numpy's default)."""
    if not xs:
        return None
    s = sorted(xs)
    pos = (len(s) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def bootstrap_mean_ci(xs: list[float], reps: int = 2000, seed: int = 0) -> tuple[float, float] | None:
    if not xs:
        return None
    if len(set(xs)) == 1:
        return xs[0], xs[0]
    rng = random.Random(seed)
    n = len(xs)
    means = sorted(sum(rng.choice(xs) for _ in range(n)) / n for _ in range(reps))
    return quantile(means, 0.025), quantile(means, 0.975)


def describe(xs: list[float]) -> dict | None:
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    ci = bootstrap_mean_ci(xs)
    return {
        "n": len(xs), "mean": statistics.fmean(xs), "sd": statistics.stdev(xs) if len(xs) > 1 else None,
        "median": statistics.median(xs), "min": min(xs), "max": max(xs),
        "ci95": list(ci) if ci else None,
    }


def episode_metrics(log: list[dict], end: dict) -> dict:
    """Measures of one episode from its log (the page's event list) and end.json."""
    end_tick = end.get("tick") or max((e["tick"] for e in log), default=0)
    milestone_ticks: dict[str, int] = {}
    for e in log:
        if e["type"] == "milestone":
            milestone_ticks.setdefault(str(e["k"]), e["tick"])
    # time with keys held
    held, cur_keys, cur_tick = 0, [], 0
    for e in log:
        if e["type"] != "input":
            continue
        if cur_keys:
            held += e["tick"] - cur_tick
        cur_keys, cur_tick = e.get("keys") or [], e["tick"]
    if cur_keys:
        held += max(0, end_tick - cur_tick)
    calls = [e["event"] for e in log if e["type"] == "agent" and (e.get("event") or {}).get("type") == "model_call"]
    lat = [c["latency_s"] for c in calls if isinstance(c.get("latency_s"), (int, float))]
    total = lambda key: sum(c.get(key) or 0 for c in calls)  # noqa: E731
    return {
        "milestone_ticks": milestone_ticks,
        "held_share": held / end_tick if end_tick else None,
        "frames_sampled": sum(1 for e in log if e["type"] == "frame" and e.get("sample")),
        "calls": len(calls),
        "invalid_calls": sum(1 for c in calls if not c.get("valid")),
        "failed_calls": sum(1 for c in calls if str(c.get("invalid_reason") or "").startswith("call failed")),
        "latencies_s": [round(x, 4) for x in lat],
        "images_per_call": statistics.fmean([len(c.get("images") or []) for c in calls]) if calls else None,
        "prompt_tokens": total("prompt_tokens"),
        "completion_tokens": total("completion_tokens"),
        "reasoning_tokens": total("reasoning_tokens"),
        "cost_usd": total("cost_usd"),
    }


def summarize(episodes: list[dict], milestones_total: int | None = None) -> dict:
    """Summary over the finished episodes (success or time limit; aborted ones are left out).
    The first keys are those of the first batch.json version, so old views still work."""
    done = [e for e in episodes if e.get("reason") in ("success", "time_limit")]
    n = len(done)
    wins = [e for e in done if e.get("success")]
    times = [e["time_ms"] for e in wins]
    progress = [e["progress"] for e in done if e.get("progress") is not None]
    hits = [e.get("hits", 0) for e in done]
    deaths = [e.get("deaths", 0) for e in done]
    out = {
        "episodes": n,
        "successes": len(wins),
        "success_rate": len(wins) / n if n else None,
        "mean_time_to_success_ms": round(statistics.fmean(times)) if times else None,
        "median_time_to_success_ms": round(statistics.median(times)) if times else None,
        "mean_deaths": statistics.fmean(deaths) if done else None,
        "mean_hits": statistics.fmean(hits) if done else None,
        "mean_progress": statistics.fmean(progress) if progress else None,
        # ---- since STATS_VERSION 1
        "stats_version": STATS_VERSION,
        "success_ci95": list(wilson(len(wins), n)) if n else None,
        "time_to_success_ms": describe(times),
        "progress": describe(progress),
        "hits": describe(hits),
        "deaths": describe(deaths),
        "time_ms": describe([e["time_ms"] for e in done]),
    }
    m = milestones_total or 0
    if m and done:
        reached = [len(e.get("milestone_ticks") or {}) if "milestone_ticks" in e else round((e.get("progress") or 0) * m)
                   for e in done]
        out["milestones"] = {
            "total": m,
            "reached": [{"k": k, "episodes": sum(1 for r in reached if r >= k),
                         "share": sum(1 for r in reached if r >= k) / n,
                         "time_ms": describe([t * 1000 / TICK_HZ for e in done
                                              if (t := (e.get("milestone_ticks") or {}).get(str(k))) is not None])}
                        for k in range(1, m + 1)],
            "ended_with": [sum(1 for r in reached if r == j) for j in range(m + 1)],
        }
    else:
        out["milestones"] = None
    with_calls = [e for e in done if e.get("calls")]
    if with_calls:
        lat = [x for e in with_calls for x in e.get("latencies_s") or []]
        calls = sum(e["calls"] for e in with_calls)
        out["model"] = {
            "calls": calls,
            "calls_per_episode": describe([e["calls"] for e in with_calls]),
            "invalid_share": sum(e.get("invalid_calls", 0) for e in with_calls) / calls,
            "failed_calls": sum(e.get("failed_calls", 0) for e in with_calls),
            "latency_s": {"n": len(lat), "mean": statistics.fmean(lat) if lat else None,
                          "median": quantile(lat, 0.5), "p90": quantile(lat, 0.9), "max": max(lat, default=None)},
            "images_per_call": describe([e["images_per_call"] for e in with_calls if e.get("images_per_call") is not None]),
            "prompt_tokens_per_call": sum(e.get("prompt_tokens", 0) for e in with_calls) / calls,
            "completion_tokens_per_call": sum(e.get("completion_tokens", 0) for e in with_calls) / calls,
            "cost_usd_total": sum(e.get("cost_usd", 0) for e in with_calls),
            "cost_usd_per_episode": describe([e.get("cost_usd", 0) for e in with_calls]),
        }
    else:
        out["model"] = None
    out["held_share"] = describe([e["held_share"] for e in done if e.get("held_share") is not None])
    return out
