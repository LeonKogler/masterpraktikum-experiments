"""Sweeps: one agent, every combination of some of its options, on several tasks, N runs each,
one batch after another on one page (for the frame-count ablation).

    uv run python -m rapid3d.sweep fast_agent --tasks r3_barrels,r4_gates --runs 10 --seed 101 \\
        --grid mode=sync --grid frames=1,2,4,8 --grid spacing_s=turns,0.25,1,4

Every (setting, task) is an ordinary batch in runs/agent/ (batch.json says which sweep it
belongs to), so all its statistics and episodes are shown as usual. The sweep itself is
runs/sweeps/<time>_<agent>/sweep.json: the plan, the batch of each item and the status. The
web app starts sweeps from agent mode and compares their batches at #/sweeps/<id>.

All batches use the same seeds (seed ... seed+N-1), so settings can be compared seed by seed.
Settings that differ only in options without effect (the agent's CANONICAL, e.g. the spacing
with one image) are run once. The order is setting by setting, the tasks of a setting one
after another; a failed batch stops the sweep (e.g. no API key), a stopped one too.
"""

from __future__ import annotations

import argparse
import asyncio
import errno
import itertools
import json
import time
from pathlib import Path

from .agents import AgentInfo, discover, params_tag
from .batch import needs_refresh, new_batch_dir, refresh_stats, run_batch
from .gateway import Page

# time limits for the estimate printed before a sweep (the page knows the real ones)
TIME_LIMIT_S = {"r": 120, "p": 180}


def time_limit(task: str) -> float:
    return TIME_LIMIT_S.get(task[:1], 180)


def plan(agent: AgentInfo, grid: dict[str, list], tasks: list[str]) -> list[dict]:
    """The items of a sweep: every combination of the grid's values (other options at their
    defaults), canonical and without repeats, times the tasks. Raises ValueError for an
    unknown option or value."""
    names = list(grid)
    if not tasks:
        raise ValueError("no task")
    for n in names:
        if not grid[n]:
            raise ValueError(f"no value for {n}")
    settings: list[dict] = []
    for values in itertools.product(*(grid[n] for n in names)):
        p = agent.check_params(dict(zip(names, values)))
        if agent.canonical:
            p = agent.check_params(agent.canonical(p))
        if p not in settings:
            settings.append(p)
    return [{"params": p, "task": t, "batch": None, "status": "waiting"} for p in settings for t in tasks]


def new_sweep_dir(root: Path, agent: str) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    d, n = root / f"{stamp}_{agent}", 2
    while d.exists():
        d, n = root / f"{stamp}_{agent}_{n}", n + 1
    d.mkdir(parents=True)
    return d


async def run_sweep(page: Page, agent: str, items: list[dict], runs: int, seed: int, folder: Path,
                    batch_root: Path, speed: float = 1, grid: dict | None = None, state: dict | None = None) -> dict:
    """Run the items one after another; returns the final sweep.json content. `state`, if
    given, is the dict that is kept up to date (the gateway reads the running batch from it).
    Cancelling the task stops the running batch and the sweep."""
    found = discover()[agent]
    sweep = state if state is not None else {}
    sweep.update({
        "id": folder.name, "agent": agent, "description": found.description, "grid": grid or {},
        "tasks": list(dict.fromkeys(i["task"] for i in items)), "runs": runs, "seed": seed, "speed": speed,
        "status": "running", "error": None, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "finished": None,
        "current": None, "items": items,
    })

    def write() -> None:
        (folder / "sweep.json").write_text(json.dumps(sweep, indent=1))

    write()
    try:
        for k, item in enumerate(items):
            bdir = new_batch_dir(batch_root, agent, item["task"], item["params"])
            item["batch"], item["status"] = bdir.name, "running"
            sweep["current"] = k
            write()
            b = await run_batch(page, agent, item["task"], runs, seed, bdir, speed=speed, params=item["params"],
                                sweep=folder.name)
            item["status"] = b["status"]
            write()
            if b["status"] != "done":
                sweep["status"], sweep["error"] = "failed", f"batch {bdir.name}: {b.get('error')}"
                break
        else:
            sweep["status"] = "done"
    except asyncio.CancelledError:
        sweep["status"] = "stopped"
        for item in items:
            if item["status"] == "running":
                item["status"] = "stopped"
        raise
    finally:
        sweep["current"] = None
        sweep["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
        write()
    return sweep


def load_sweep(folder: Path, batch_root: Path, running: set[str], running_batches: set[str]) -> dict:
    """sweep.json with the full batch.json of each item that has started ("batches")."""
    s = json.loads((folder / "sweep.json").read_text())
    if s.get("status") == "running" and s["id"] not in running:
        s["status"] = "interrupted"
    batches = []
    for item in s.get("items", []):
        f = batch_root / str(item.get("batch")) / "batch.json"
        if not item.get("batch") or not f.exists():
            continue
        b = json.loads(f.read_text())
        if b.get("status") == "running" and b["id"] not in running_batches:
            b["status"] = "interrupted"
        if needs_refresh(b):
            b = refresh_stats(f.parent, b)
        batches.append(b)
    s["batches"] = batches
    return s


def list_sweeps(root: Path, running: set[str]) -> list[dict]:
    out = []
    for f in sorted(root.glob("*/sweep.json"), reverse=True):
        try:
            s = json.loads(f.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if s.get("status") == "running" and s.get("id") not in running:
            s["status"] = "interrupted"
        out.append(s)
    return out


def parse_grid(pairs: list[str]) -> dict[str, list[str]]:
    grid: dict[str, list[str]] = {}
    for p in pairs:
        name, _, values = p.partition("=")
        grid[name] = [v for v in values.split(",") if v]
    return grid


async def main(a: argparse.Namespace) -> None:
    from .gateway import Gateway
    agents = discover()
    if a.agent not in agents or agents[a.agent].play is None:
        raise SystemExit(f"agent {a.agent}: {agents[a.agent].error if a.agent in agents else 'not found'}")
    tasks = [t for t in a.tasks.split(",") if t]
    try:
        items = plan(agents[a.agent], parse_grid(a.grid), tasks)
    except ValueError as e:
        raise SystemExit(f"agent {a.agent}: {e}") from None
    n_set = len(items) // len(tasks)
    print(f"{n_set} settings x {len(tasks)} tasks x {a.runs} runs = {len(items) * a.runs} episodes, "
          f"at most {sum(time_limit(i['task']) for i in items) * a.runs / 3600:.1f} h", flush=True)
    for item in items[::len(tasks)]:
        print("  ", params_tag(item["params"]))
    if a.dry_run:
        return
    async with Gateway(port=a.port) as gw:
        print(f"open {gw.agent_url} in a browser and keep the tab visible", flush=True)
        page = await gw.page()
        folder = new_sweep_dir(gw.runs / "sweeps", a.agent)
        print(f"results: {folder} and http://127.0.0.1:8780/#/sweeps/{folder.name} (main server)", flush=True)
        s = await run_sweep(page, a.agent, items, a.runs, a.seed, folder, gw.batch_root, speed=a.speed,
                            grid=parse_grid(a.grid))
        print(f"sweep {s['status']}" + (f": {s['error']}" if s["error"] else ""))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Run every combination of some agent options on several tasks.")
    ap.add_argument("agent")
    ap.add_argument("--tasks", required=True, help="comma-separated task ids")
    ap.add_argument("--grid", action="append", default=[], metavar="NAME=V1,V2,...",
                    help="values of one option; repeatable; options not given keep their default")
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--seed", type=int, default=101, help="seed of the first run; the same seeds for every batch")
    ap.add_argument("--speed", type=float, default=1)
    ap.add_argument("--port", type=int, default=8781)
    ap.add_argument("--dry-run", action="store_true", help="only print the plan")
    args = ap.parse_args()
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        raise SystemExit(f"port {args.port} is already in use; start with --port <other>") from None
