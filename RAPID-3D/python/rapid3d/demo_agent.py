"""A scripted agent that exercises the whole platform interface without calling a model.

It plays the test room in the sequential mode, with the thinking times and action lists of
the E0 recording as stand-ins for model answers: look, "think" (sleep for the recorded
thinking time while the world keeps running), log a stand-in model call, act, wait until the
list has run out, look again.

    uv run python -m rapid3d.demo_agent           # then open http://127.0.0.1:8780/#/agent
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from .actions import check_actions
from .gateway import EpisodeEnded, Gateway, Page

E0_FRAMES = Path(__file__).resolve().parents[3] / "E0" / "experiments" / "frames" / "test_room" / "frames.json"
FALLBACK_TURNS = [{"think_ms": 600, "actions": [["turn", 75, 0], ["w", 1500]]},
                  {"think_ms": 600, "actions": [["w", 2000]]}]


def load_turns() -> list[dict]:
    if E0_FRAMES.exists():
        return json.loads(E0_FRAMES.read_text())["turns"]
    return FALLBACK_TURNS


async def play(page: Page, seed: int, turns: list[dict], max_turns: int | None = None) -> dict:
    info = await page.reset("test_room", seed=seed, meta={"agent": "demo_agent", "mode": "sequential"})
    keys = list(info["task"]["keys"])
    print(f"episode started: {info['task']['id']} seed {seed}; run folder {page.run_dir}", flush=True)
    try:
        for k, turn in enumerate(turns[:max_turns]):
            frame = await page.observe()
            await asyncio.sleep(turn["think_ms"] / 1000)       # the world keeps running
            err = check_actions(turn["actions"], keys)
            tick = await page.log({"type": "model_call", "model": "scripted", "frame_ids": [frame.frame_id],
                                   "think_ms": turn["think_ms"], "answer": {"actions": turn["actions"]},
                                   "valid": err is None})
            r = await page.act(turn["actions"])
            print(f"turn {k}: frame at tick {frame.tick}, answer logged at {tick}, "
                  f"actions ticks {r['applies_tick']}-{r['ends_tick']}", flush=True)
            if r["valid"]:
                await page.wait_actions_done(r["applies_tick"])
        await page.abort()
    except EpisodeEnded:
        pass
    return await page.episode_end(timeout=10)


async def main(port: int, seed: int, max_turns: int | None) -> None:
    async with Gateway(port=port) as gw:
        print(f"open {gw.agent_url} in a browser (keep the tab visible)", flush=True)
        page = await gw.page()
        end = await play(page, seed, load_turns(), max_turns)
        print(f"episode ended: {end}; log in {page.run_dir}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8780)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--turns", type=int, default=None, help="stop after this many turns")
    a = ap.parse_args()
    asyncio.run(main(a.port, a.seed, a.turns))
