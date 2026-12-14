"""Batches: one agent plays one task N times, with the seeds seed, seed+1, ..., seed+N-1.

Each batch gets a folder runs/agent/<time>_<agent>[_<params>]_<task>/ with
    batch.json                   settings (with the agent's params), status, one entry per
                                 finished episode with its measures, summary (stats.py)
    run01_seed1/ ...             one folder per episode (frames/, reset.json, log.json, end.json)
batch.json is rewritten after every episode, so a running batch can be watched.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from .agents import discover, params_tag
from .gateway import Page, run_episode
from .stats import STATS_VERSION, episode_metrics, summarize


def new_batch_dir(root: Path, agent: str, task: str, params: dict | None = None) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"{stamp}_{agent}" + (f"_{params_tag(params)}" if params else "") + f"_{task}"
    d, n = root / name, 2
    while d.exists():
        d, n = root / f"{name}_{n}", n + 1
    d.mkdir(parents=True)
    return d


def episode_entry(k: int, seed: int, run_dir: Path, end: dict) -> dict:
    log = json.loads((run_dir / "log.json").read_text()) if (run_dir / "log.json").exists() else []
    return {
        "run": k, "seed": seed, "dir": run_dir.name, **end,
        "frames": sum(1 for e in log if e["type"] == "frame" and not e.get("sample")),
        "acts": sum(1 for e in log if e["type"] == "act"),
        "agent_events": sum(1 for e in log if e["type"] == "agent"),
        "lag_events": sum(1 for e in log if e["type"] == "lag"),
        **episode_metrics(log, end),
    }


def refresh_stats(folder: Path, batch: dict) -> dict:
    """Recompute the episodes' measures and the summary of a finished batch from its episode
    folders (for batches written before stats.py), and save batch.json."""
    eps = []
    for e in batch.get("episodes", []):
        d = folder / e.get("dir", "")
        end = json.loads((d / "end.json").read_text()) if (d / "end.json").exists() else None
        if end is None:
            eps.append(e)
            continue
        batch.setdefault("milestones_total", end.get("milestones_total"))
        eps.append({**e, **episode_entry(e["run"], e["seed"], d, end)})
    batch["episodes"] = eps
    batch["summary"] = summarize(eps, batch.get("milestones_total"))
    (folder / "batch.json").write_text(json.dumps(batch, indent=1))
    return batch


def needs_refresh(batch: dict) -> bool:
    return (batch.get("summary") or {}).get("stats_version") != STATS_VERSION and batch.get("status") != "running"


async def run_batch(page: Page, agent: str, task: str, runs: int, seed: int, folder: Path,
                    speed: float = 1, params: dict | None = None, sweep: str | None = None) -> dict:
    """Run the batch on this page; returns the final batch.json content. Cancelling the task
    that runs it stops the batch (the running episode is aborted, status "stopped").
    `params`: values for the agent's PARAMS (checked, defaults filled in). `sweep`: the id of
    the sweep it belongs to, if any."""
    found = discover().get(agent)
    if found is None or found.play is None:
        raise ValueError(f"agent {agent!r} " + (f"cannot be loaded: {found.error}" if found else "not found"))
    play = found.play
    params = found.check_params(params)
    batch = {
        "id": folder.name, "agent": agent, "params": params, "sweep": sweep, "description": found.description, "task": task,
        "runs": runs, "seed": seed, "speed": speed, "status": "running", "error": None,
        "started": time.strftime("%Y-%m-%d %H:%M:%S"), "finished": None, "current": None,
        "milestones_total": None, "episodes": [], "summary": summarize([]),
    }

    def write() -> None:
        batch["summary"] = summarize(batch["episodes"], batch["milestones_total"])
        (folder / "batch.json").write_text(json.dumps(batch, indent=1))

    write()
    try:
        for k in range(runs):
            s = seed + k
            run_dir = folder / f"run{k + 1:02d}_seed{s}"
            batch["current"] = {"run": k + 1, "seed": s, "started_wall": time.time()}
            write()

            async def agent_fn(p: Page, info: dict, k: int = k) -> None:
                await play(p, {**info, "run": k + 1, "runs": runs, "params": params})

            end = await run_episode(page, agent_fn, task, s, speed=speed, run_dir=run_dir,
                                    meta={"agent": agent, "params": params, "batch": folder.name, "sweep": sweep,
                                          "run": k + 1})
            if batch["milestones_total"] is None:
                batch["milestones_total"] = end.get("milestones_total")
            batch["episodes"].append(episode_entry(k + 1, s, run_dir, end))
            write()
        batch["status"] = "done"
    except asyncio.CancelledError:
        batch["status"] = "stopped"
        await asyncio.shield(page._abort())
        raise
    except Exception as e:
        batch["status"], batch["error"] = "failed", f"{type(e).__name__}: {e}"
    finally:
        batch["current"] = None
        batch["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
        write()
    return batch


def list_batches(root: Path, running: set[str]) -> list[dict]:
    """All batches under root, newest first. A batch that says "running" but is not running in
    this server (it was stopped by a restart) is shown as "interrupted"."""
    out = []
    for f in sorted(root.glob("*/batch.json"), reverse=True):
        try:
            b = json.loads(f.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if b.get("status") == "running" and b.get("id") not in running:
            b["status"] = "interrupted"
        out.append(b)
    return out
