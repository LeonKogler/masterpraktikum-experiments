"""Run an agent from the command line, without the web app's form (e.g. on a machine where
only a script opens the browser tab). Starts its own gateway; open the printed URL.

    uv run python -m rapid3d.run random_agent --task test_room --runs 5 --seed 1
    uv run python -m rapid3d.run fast_agent --task r3_barrels --runs 10 \
        --param mode=sync --param frames=4 --param spacing_s=0.5

The batch is stored and shown like one started from the web app (runs/agent/, #/results).
"""

from __future__ import annotations

import argparse
import asyncio
import errno
import json

from .agents import discover
from .batch import new_batch_dir, run_batch
from .gateway import Gateway


async def main(a: argparse.Namespace) -> None:
    agents = discover()
    if a.agent not in agents or agents[a.agent].play is None:
        known = ", ".join(n for n, x in agents.items() if x.play)
        err = agents[a.agent].error if a.agent in agents else "not found"
        raise SystemExit(f"agent {a.agent}: {err}; usable agents: {known}")
    try:
        params = agents[a.agent].check_params(dict(p.split("=", 1) for p in a.param))
    except ValueError as e:
        raise SystemExit(f"agent {a.agent}: {e}") from None
    async with Gateway(port=a.port) as gw:
        print(f"open {gw.agent_url} in a browser and keep the tab visible", flush=True)
        page = await gw.page()
        folder = new_batch_dir(gw.batch_root, a.agent, a.task, params)
        print(f"running {a.runs} episode(s) of {a.task}; results in {folder}", flush=True)
        batch = await run_batch(page, a.agent, a.task, a.runs, a.seed, folder, speed=a.speed, params=params)
        for e in batch["episodes"]:
            print(f"  run {e['run']} seed {e['seed']}: {e['reason']} at {e['time_ms'] / 1000:.1f} s, deaths {e['deaths']}")
        s = batch["summary"]
        print(json.dumps({"status": batch["status"], "error": batch["error"],
                          **{k: s[k] for k in ("episodes", "successes", "success_rate", "success_ci95",
                                               "mean_progress", "mean_hits", "mean_time_to_success_ms")}}, indent=1))
        print("all statistics: batch.json and the web app (#/results)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("agent", help="file name in rapid3d/agents/ without .py")
    ap.add_argument("--task", default="test_room")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--seed", type=int, default=1, help="seed of the first run; run k uses seed + k - 1")
    ap.add_argument("--speed", type=float, default=1, help="world-speed multiplier (1 in experiments)")
    ap.add_argument("--port", type=int, default=8781)
    ap.add_argument("--param", action="append", default=[], metavar="NAME=VALUE",
                    help="a value for one of the agent's PARAMS (e.g. frames=4); repeatable")
    args = ap.parse_args()
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        raise SystemExit(f"port {args.port} is already in use; start with --port <other>") from None
