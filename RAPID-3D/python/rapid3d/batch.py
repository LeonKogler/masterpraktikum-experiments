"""Batches: one agent plays one task N times, with the seeds seed, seed+1, ..., seed+N-1.

Each batch gets a folder runs/agent/<time>_<agent>_<task>/ with
    batch.json                   settings, status, one entry per finished episode, summary
    run01_seed1/ ...             one folder per episode (frames/, reset.json, log.json, end.json)
batch.json is rewritten after every episode, so a running batch can be watched.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from .agents import discover
from .gateway import Page, run_episode


def summarize(episodes: list[dict]) -> dict:
    """Success rate, time to success, progress (share of milestones), hits and deaths over the
    finished episodes. Progress is None for tasks without milestones."""
    done = [e for e in episodes if e.get("reason") in ("success", "time_limit")]
    wins = [e for e in done if e["success"]]
    times = sorted(e["time_ms"] for e in wins)
    progress = [e["progress"] for e in done if e.get("progress") is not None]
    return {
        "episodes": len(done),
        "successes": len(wins),
        "success_rate": len(wins) / len(done) if done else None,
        "mean_time_to_success_ms": round(sum(times) / len(times)) if times else None,
        "median_time_to_success_ms": times[len(times) // 2] if times else None,
        "mean_deaths": sum(e["deaths"] for e in done) / len(done) if done else None,
        "mean_hits": sum(e.get("hits", 0) for e in done) / len(done) if done else None,
        "mean_progress": sum(progress) / len(progress) if progress else None,
    }


def new_batch_dir(root: Path, agent: str, task: str) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    d, n = root / f"{stamp}_{agent}_{task}", 2
    while d.exists():
        d, n = root / f"{stamp}_{agent}_{task}_{n}", n + 1
    d.mkdir(parents=True)
    return d


async def run_batch(page: Page, agent: str, task: str, runs: int, seed: int, folder: Path,
                    speed: float = 1) -> dict:
    """Run the batch on this page; returns the final batch.json content. Cancelling the task
    that runs it stops the batch (the running episode is aborted, status "stopped")."""
    found = discover().get(agent)
    if found is None or found.play is None:
        raise ValueError(f"agent {agent!r} " + (f"cannot be loaded: {found.error}" if found else "not found"))
    play = found.play
    batch = {
        "id": folder.name, "agent": agent, "description": found.description, "task": task,
        "runs": runs, "seed": seed, "speed": speed, "status": "running", "error": None,
        "started": time.strftime("%Y-%m-%d %H:%M:%S"), "finished": None, "current": None,
        "episodes": [], "summary": summarize([]),
    }

    def write() -> None:
        batch["summary"] = summarize(batch["episodes"])
        (folder / "batch.json").write_text(json.dumps(batch, indent=1))

    write()
    try:
        for k in range(runs):
            s = seed + k
            run_dir = folder / f"run{k + 1:02d}_seed{s}"
            batch["current"] = {"run": k + 1, "seed": s, "started_wall": time.time()}
            write()

            async def agent_fn(p: Page, info: dict, k: int = k) -> None:
                await play(p, {**info, "run": k + 1, "runs": runs})

            end = await run_episode(page, agent_fn, task, s, speed=speed, run_dir=run_dir,
                                    meta={"agent": agent, "batch": folder.name, "run": k + 1})
            log = json.loads((run_dir / "log.json").read_text()) if (run_dir / "log.json").exists() else []
            batch["episodes"].append({
                "run": k + 1, "seed": s, "dir": run_dir.name, **end,
                "frames": sum(1 for e in log if e["type"] == "frame"),
                "acts": sum(1 for e in log if e["type"] == "act"),
                "agent_events": sum(1 for e in log if e["type"] == "agent"),
                "lag_events": sum(1 for e in log if e["type"] == "lag"),
            })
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
