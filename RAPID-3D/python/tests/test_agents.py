"""Agent discovery and the random agent, without a browser."""

import asyncio
import unittest

from rapid3d.agents import discover

INFO = {"seed": 7, "speed": 1000, "task": {"keys": {"w": "forward", "a": "left", "s": "back", "d": "right"}}}


class FakePage:
    def __init__(self):
        self.acts = []

    async def act(self, keys=(), yaw=0, pitch=0):
        self.acts.append((sorted(keys), yaw, pitch))
        return 0


async def random_moves(seed: int, n: int = 20) -> list:
    page = FakePage()
    play = discover()["random_agent"].play
    task = asyncio.create_task(play(page, {**INFO, "seed": seed}))
    while len(page.acts) < n:
        await asyncio.sleep(0.001)
    task.cancel()
    return page.acts[:n]


class Agents(unittest.IsolatedAsyncioTestCase):
    def test_discover(self):
        agents = discover()
        self.assertIn("random_agent", agents)
        a = agents["random_agent"]
        self.assertIsNone(a.error)
        self.assertTrue(a.description)
        self.assertEqual(set(a.public()), {"name", "description", "error", "params"})
        self.assertEqual(a.public()["params"], [])
        self.assertEqual(a.check_params(None), {})

    async def test_random_agent(self):
        moves = await random_moves(7)
        for keys, yaw, pitch in moves:
            self.assertTrue(1 <= len(keys) <= 2 and set(keys) <= {"w", "a", "s", "d"}, keys)
            self.assertTrue(-90 <= yaw <= 90)
            self.assertEqual(pitch, 0)
        self.assertGreater(len({tuple(k) for k, _, _ in moves}), 3, "keys vary")
        self.assertEqual(moves, await random_moves(7), "same seed, same moves")
        self.assertNotEqual(moves, await random_moves(8))


if __name__ == "__main__":
    unittest.main()
