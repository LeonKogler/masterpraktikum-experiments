"""End-to-end test of the agent interface: the real gateway talks to the real platform code
(AgentSession, live clock, executor, test room) running in Node without WebGL
(web/scripts/headless_page.ts). Then the saved log is replayed (web/scripts/replay.ts)."""

import asyncio
import json
import shutil
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

from rapid3d.gateway import EpisodeEnded, Gateway, PlatformError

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

    async def test_episode(self):
        p = self.page
        self.assertIn("test_room", p.hello["tasks"])
        with self.assertRaises(PlatformError):
            await p.reset("no_such_task", seed=1)
        info = await p.reset("test_room", seed=1, meta={"agent": "test"})
        self.assertEqual(info["frame"], {"width": 768, "height": 432, "vertical_fov_deg": 60})
        self.assertEqual(info["task"]["sentence"], "Walk onto the green field on the floor.")

        f0 = await p.observe()
        self.assertTrue(f0.png.startswith(b"\x89PNG") and f0.path.exists())
        await asyncio.sleep(0.3)                               # the world runs while we "think"
        f1 = await p.observe()
        self.assertGreaterEqual(f1.tick - f0.tick, 12, "about 60 ticks per second")

        bad = await p.act(["w", 400])
        self.assertFalse(bad["valid"])
        self.assertTrue(bad["error"].startswith("single action without the outer list"))

        r = await p.act([["turn", 75, 0], ["w", 200]])         # 12 ticks
        self.assertTrue(r["valid"])
        self.assertEqual(r["applies_tick"], r["received_tick"] + 1)
        self.assertEqual(r["ends_tick"], r["applies_tick"] + 11)
        done = await p.wait_actions_done(r["applies_tick"], timeout=5)
        self.assertEqual(done, r["ends_tick"])

        # R4: a new list may arrive while one is running; it replaces the rest
        r1 = await p.act([["w", 5000]])
        r2 = await p.act([["w", 3000]])
        self.assertTrue(r1["valid"] and r2["valid"])
        logged_at = await p.log({"type": "model_call", "model": "none", "latency_ms": 0})
        self.assertGreaterEqual(logged_at, r2["received_tick"])
        with self.assertRaises(EpisodeEnded):                 # walks into the goal before 3 s are over
            await p.wait_actions_done(r2["applies_tick"], timeout=10)
        end = await p.episode_end(timeout=5)
        self.assertEqual(end["reason"], "success")

        log = json.loads((p.run_dir / "log.json").read_text())
        types = [e["type"] for e in log]
        for t in ("episode_start", "frame", "actions", "actions_done", "agent", "input", "episode_end"):
            self.assertIn(t, types)
        acts = [e for e in log if e["type"] == "actions"]
        self.assertEqual([a["valid"] for a in acts], [False, True, True, True])
        self.assertEqual(sorted(x.name.split("_")[0] for x in (p.run_dir / "frames").iterdir()), ["00000", "00001"])

        replay = subprocess.run([NODE, "scripts/replay.ts", str(p.run_dir / "log.json")], cwd=WEB,
                                capture_output=True, text=True)
        self.assertEqual(replay.returncode, 0, replay.stdout + replay.stderr)
        self.assertTrue(json.loads(replay.stdout)["same"])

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
