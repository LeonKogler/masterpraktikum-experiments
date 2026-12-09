"""A scripted agent that exercises the whole platform interface without calling a model.

It plays the test room in the sequential mode, with the thinking times and action lists of
the E0 recording as stand-ins for model answers: look, "think" (sleep for the recorded
thinking time while the world keeps running), log a stand-in model call, play the action list
through page.act (run_actions), look again. It has no code for the end of the episode:
run_episode stops it on success or at the time limit.

    uv run python -m rapid3d.demo_agent           # then open http://127.0.0.1:8780/#/agent
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from .actions import check_actions, run_actions
from .gateway import Gateway, Page, run_episode

E0_FRAMES = Path(__file__).resolve().parents[3] / "E0" / "experiments" / "frames" / "test_room" / "frames.json"
FALLBACK_TURNS = [{"think_ms": 600, "actions": [["turn", 75, 0], ["w", 1500]]},
                  {"think_ms": 600, "actions": [["w", 2000]]}]


def load_turns() -> list[dict]:
    if E0_FRAMES.exists():
        return json.loads(E0_FRAMES.read_text())["turns"]
    return FALLBACK_TURNS


def make_agent(turns: list[dict]):
    """A sequential agent: look, think, act out the list, look again."""
    async def agent(page: Page, info: dict) -> None:
        keys = list(info["task"]["keys"])
        for k, turn in enumerate(turns):
            frame = await page.observe()
            await asyncio.sleep(turn["think_ms"] / 1000)       # the world keeps running
            err = check_actions(turn["actions"], keys)
            tick = await page.log({"type": "model_call", "model": "scripted", "frame_ids": [frame.frame_id],
                                   "think_ms": turn["think_ms"], "answer": {"actions": turn["actions"]},
                                   "valid": err is None})
            print(f"turn {k}: frame at tick {frame.tick}, answer at tick {tick}", flush=True)
            if err is None:
                await run_actions(page, turn["actions"], speed=info["speed"])
        print("no turns left; the episode runs on to its time limit", flush=True)
    return agent


async def main(port: int, seed: int, max_turns: int | None) -> None:
    async with Gateway(port=port) as gw:
        print(f"open {gw.agent_url} in a browser (keep the tab visible)", flush=True)
        page = await gw.page()
        end = await run_episode(page, make_agent(load_turns()[:max_turns]), "test_room", seed=seed,
                                meta={"agent": "demo_agent", "mode": "sequential"})
        print(f"episode ended: {end}; log in {page.run_dir}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8780)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--turns", type=int, default=None, help="stop after this many turns")
    a = ap.parse_args()
    asyncio.run(main(a.port, a.seed, a.turns))
