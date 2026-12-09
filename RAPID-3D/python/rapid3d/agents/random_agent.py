"""Random agent: a lower bound for every task.

It repeats one move until the episode ends: turn by a random angle, then hold one or two of
the task's keys, chosen at random, for a random 200 to 5000 ms of game time. It never looks
at a frame. Its random numbers come from the episode's seed, so the same seed gives the same
moves (their timing still has the usual jitter of up to one tick).
"""

from __future__ import annotations

import asyncio
import random

DESCRIPTION = "Random keys (one or two at a time) for 200-5000 ms each, with a random turn of up to ±90° before each press. Never looks."

MIN_MS, MAX_MS = 200, 5000
MAX_TURN_DEG = 90


async def play(page, info: dict) -> None:
    rng = random.Random(info["seed"])
    keys = sorted(info["task"]["keys"])
    while True:
        held = rng.sample(keys, rng.randint(1, min(2, len(keys))))
        yaw = round(rng.uniform(-MAX_TURN_DEG, MAX_TURN_DEG), 1)
        ms = rng.uniform(MIN_MS, MAX_MS)
        await page.act(held, yaw=yaw)
        await asyncio.sleep(ms / 1000 / info["speed"])
