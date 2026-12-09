"""End-to-end test of the agent interface: the real gateway talks to the real platform code
(AgentSession, live clock, test room) running in Node without WebGL
(web/scripts/headless_page.ts). Then the saved log is replayed (web/scripts/replay.ts)."""

import asyncio
import json
import shutil
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

from rapid3d.actions import run_actions
from rapid3d.gateway import EpisodeEnded, Gateway, PlatformError, run_episode

WEB = Path(__file__).resolve().parents[2] / "web"
NODE = shutil.which("node")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(NODE, "node not installed")
class EndToEnd(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.gw = Gateway(port=free_port(), runs=self.tmp)
        await self.gw.start()
        self.proc = await asyncio.create_subprocess_exec(
            NODE, "scripts/headless_page.ts", f"ws://127.0.0.1:{self.gw.port}/ws", cwd=WEB)
        self.page = await self.gw.page(timeout=15)

    async def asyncTearDown(self):
        await self.gw.stop()
        try:
            await asyncio.wait_for(self.proc.wait(), 5)
        except TimeoutError:
            self.proc.kill()
        shutil.rmtree(self.tmp)

    def replay_ok(self, run_dir: Path) -> None:
        r = subprocess.run([NODE, "scripts/replay.ts", str(run_dir / "log.json")], cwd=WEB,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(json.loads(r.stdout)["same"])

    async def test_four_methods(self):
        p = self.page
        self.assertIn("test_room", p.hello["tasks"])
        with self.assertRaises(PlatformError):
            await p.reset("no_such_task", seed=1)
        await p.reset("test_room", seed=1)
        info = await p.reset("test_room", seed=1, meta={"agent": "test"})   # aborts the first one
        await asyncio.sleep(0.05)
        self.assertIsNone(p.end, "the aborted first episode must not end the second")
        self.assertEqual(info["frame"], {"width": 768, "height": 432, "vertical_fov_deg": 60})
        self.assertEqual(info["task"]["sentence"], "Walk onto the green field on the floor.")
        self.assertNotIn("max_actions", info)

        f0 = await p.observe()
        self.assertTrue(f0.png.startswith(b"\x89PNG") and f0.path.exists())
        await asyncio.sleep(0.3)                               # the world runs while we "think"
        f1 = await p.observe()
        self.assertGreaterEqual(f1.tick - f0.tick, 12, "about 60 ticks per second")

        with self.assertRaises(PlatformError):
            await p.act(["space"])
        applies = await p.act(["w"], yaw=75)                   # held until the goal is reached
        self.assertGreater(applies, f1.tick)
        logged_at = await p.log({"type": "model_call", "model": "none", "latency_ms": 0})
        self.assertGreaterEqual(logged_at, applies - 1)
        end = await p.wait_end(timeout=10)
        self.assertEqual(end["reason"], "success")
        with self.assertRaises(EpisodeEnded):
            await p.observe()
        with self.assertRaises(EpisodeEnded):
            await p.act([])

        log = json.loads((p.run_dir / "log.json").read_text())
        types = [e["type"] for e in log]
        for t in ("episode_start", "frame", "act", "agent", "input", "episode_end"):
            self.assertIn(t, types)
        acts = [e for e in log if e["type"] == "act"]
        self.assertEqual(acts[0]["keys"], ["w"])
        self.assertEqual(acts[0]["applies_tick"], applies)
        first_input = next(e for e in log if e["type"] == "input" and e["keys"])
        self.assertEqual((first_input["tick"], first_input["yaw"]), (applies, 75))
        self.assertEqual(sorted(x.name.split("_")[0] for x in (p.run_dir / "frames").iterdir()), ["00000", "00001"])
        self.replay_ok(p.run_dir)

    async def test_run_episode_stops_the_agent_on_success(self):
        cancelled = asyncio.Event()

        async def agent(page, info):
            try:
                await page.act(["w"], yaw=75)
                await asyncio.sleep(3600)                      # a model call that never returns
            except asyncio.CancelledError:
                cancelled.set()
                raise

        end = await asyncio.wait_for(run_episode(self.page, agent, "test_room", seed=1), 10)
        self.assertEqual(end["reason"], "success")
        self.assertTrue(cancelled.is_set())
        self.assertTrue((self.page.run_dir / "end.json").exists())
        self.replay_ok(self.page.run_dir)

    async def test_run_episode_after_early_return_and_with_action_lists(self):
        async def agent(page, info):
            await run_actions(page, [["turn", -90, 0], ["w", 300], ["d", 200]], speed=info["speed"])
            await page.act(["s"])
            # returns while s is held: run_episode releases it and waits for the time limit

        end = await asyncio.wait_for(run_episode(self.page, agent, "test_room", seed=2, speed=20), 10)
        self.assertEqual(end["reason"], "time_limit")
        log = json.loads((self.page.run_dir / "log.json").read_text())
        acts = [(a["keys"], a["yaw"]) for a in log if a["type"] == "act"]
        self.assertEqual(acts, [(["w"], -90), (["d"], 0), ([], 0), (["s"], 0), ([], 0)])

    async def test_run_episode_aborts_when_the_agent_fails(self):
        async def agent(page, info):
            await page.observe()
            raise ValueError("model answer could not be parsed")

        with self.assertRaises(ValueError):
            await asyncio.wait_for(run_episode(self.page, agent, "test_room", seed=1), 10)
        self.assertEqual(self.page.end["reason"], "aborted")
        self.assertTrue((self.page.run_dir / "log.json").exists())

    async def test_human_results_endpoint(self):
        import aiohttp
        async with aiohttp.ClientSession() as s:
            body = {"participant": "P01", "task": "test_room", "seed": 1, "end": {}, "log": []}
            async with s.post(f"{self.gw.url}api/results", json=body) as res:
                self.assertEqual(res.status, 200)
                path = (await res.json())["path"]
            self.assertTrue(path.startswith(f"{self.tmp.name}/human/P01/test_room/"))
            async with s.post(f"{self.gw.url}api/results", json={**body, "participant": "../x"}) as res:
                self.assertEqual(res.status, 400)


if __name__ == "__main__":
    unittest.main()
