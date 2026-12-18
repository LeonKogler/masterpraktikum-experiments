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

from rapid3d.vlm.actions import run_actions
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

    async def replay_ok(self, run_dir: Path) -> None:
        r = await asyncio.to_thread(subprocess.run, [NODE, "scripts/replay.ts", str(run_dir / "log.json")],
                                    cwd=WEB, capture_output=True, text=True)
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
        await self.replay_ok(p.run_dir)

    async def test_frame_after_run_actions_shows_the_final_turn(self):
        p = self.page
        await p.reset("test_room", seed=1)
        for _ in range(10):
            r = await run_actions(p, [["turn", 5, 0]])
            f = await p.observe()
            self.assertGreaterEqual(f.tick, r["end_tick"])
        await p._abort()

    async def test_async_agent_end_to_end(self):
        from tests.test_async_agent import ScriptedModel
        from rapid3d.vlm.async_agent import make_async_agent
        from rapid3d.vlm.models import FAST
        model = ScriptedModel(['{"actions": [["turn", 75, 0], ["w", 1000]], "memory": null}']
                              + ['{"actions": [["w", 1000]], "memory": null}'] * 100, latency_ms=300)
        from rapid3d.vlm.frames import FrameSpec
        agent = make_async_agent(FAST, FrameSpec(1, 1), client=lambda s: model, first_latency_s=0.3)
        end = await asyncio.wait_for(run_episode(self.page, agent, "test_room", seed=1, speed=4), 15)
        self.assertEqual(end["reason"], "success")
        log = json.loads((self.page.run_dir / "log.json").read_text())
        chunks = [e["event"] for e in log if e["type"] == "agent" and e["event"]["type"] == "chunk"]
        self.assertGreaterEqual(len(chunks), 3)
        released = [e for e in log if e["type"] == "input" and not e["keys"] and chunks[0]["start_tick"] < e["tick"] < end["tick"]]
        self.assertEqual(released, [], "no key release between chunks when the model is fast enough")
        await self.replay_ok(self.page.run_dir)

    async def test_agent_with_spaced_frames_end_to_end(self):
        from tests.test_async_agent import ScriptedModel
        from rapid3d.vlm.frames import FrameSpec
        from rapid3d.vlm.models import FAST
        from rapid3d.vlm.sync_agent import make_sync_agent
        model = ScriptedModel(['{"actions": [["turn", 75, 0], ["w", 1000]], "memory": null}']
                              + ['{"actions": [["w", 1000]], "memory": null}'] * 100, latency_ms=300)
        agent = make_sync_agent(FAST, FrameSpec(3, 0.5), client=lambda s: model)
        end = await asyncio.wait_for(run_episode(self.page, agent, "test_room", seed=1, speed=4), 15)
        self.assertEqual(end["reason"], "success")
        d = self.page.run_dir
        log = json.loads((d / "log.json").read_text())
        frames = {e["frame_id"]: e for e in log if e["type"] == "frame"}
        samples = [i for i, e in frames.items() if e.get("sample")]
        self.assertGreater(len(samples), 5, "frames taken in the background are marked")
        calls = [e["event"] for e in log if e["type"] == "agent" and e["event"]["type"] == "model_call"]
        self.assertEqual(len(calls[-1]["images"]), 3)
        used = {i for c in calls for i in c["images"]}
        saved = {int(f.name.split("_")[0]) for f in (d / "frames").iterdir()}
        self.assertTrue(used <= saved, "every image sent to the model is saved")
        self.assertFalse((set(samples) - used) & saved, "unused background frames are not saved")
        ticks = [frames[i]["tick"] for i in calls[-1]["images"]]
        self.assertTrue(all(15 <= b - a <= 45 for a, b in zip(ticks, ticks[1:])), f"about 30 ticks apart: {ticks}")
        await self.replay_ok(d)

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
        await self.replay_ok(self.page.run_dir)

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

    async def wait_batch(self, http, bid: str, timeout: float = 20) -> dict:
        async def poll():
            while True:
                async with http.get(f"{self.gw.url}api/batches/{bid}") as r:
                    b = await r.json()
                if b["status"] != "running":
                    return b
                await asyncio.sleep(0.1)
        return await asyncio.wait_for(poll(), timeout)

    async def test_batch_from_the_web_api(self):
        import aiohttp
        start = {"page_id": self.page.page_id, "agent": "random_agent", "task": "test_room", "runs": 2, "seed": 4,
                 "speed": 30}
        async with aiohttp.ClientSession() as http:
            async with http.get(f"{self.gw.url}api/agents") as r:
                self.assertIn("random_agent", [a["name"] for a in await r.json()])
            for bad, status in (({"agent": "nope"}, 400), ({"task": "nope"}, 400), ({"page_id": "nope"}, 409),
                                ({"runs": 0}, 400), ({"params": {"frames": 4}}, 400),
                                ({"agent": "gemma4_31b", "params": {"frames": 5}}, 400)):
                async with http.post(f"{self.gw.url}api/batches", json={**start, **bad}) as r:
                    self.assertEqual(r.status, status, bad)
            async with http.post(f"{self.gw.url}api/batches", json=start) as r:
                self.assertEqual(r.status, 200)
                bid = (await r.json())["id"]
            async with http.post(f"{self.gw.url}api/batches", json=start) as r:
                self.assertEqual(r.status, 409, "one batch per page at a time")
            b = await self.wait_batch(http, bid)
            self.assertEqual(b["status"], "done", b["error"])
            self.assertEqual([(e["run"], e["seed"]) for e in b["episodes"]], [(1, 4), (2, 5)])
            for e in b["episodes"]:
                self.assertIn(e["reason"], ("success", "time_limit"))
                self.assertGreater(e["acts"], 0)
            self.assertEqual(b["summary"]["episodes"], 2)
            self.assertEqual(b["params"], {})
            self.assertEqual(len(b["summary"]["success_ci95"]), 2)
            self.assertIsNotNone(b["summary"]["held_share"])
            async with http.get(f"{self.gw.url}api/batches") as r:
                self.assertEqual([x["id"] for x in await r.json()], [bid])
            async with http.get(f"{self.gw.url}api/batches/{bid}/files/{b['episodes'][0]['dir']}/log.json") as r:
                log = await r.json()
                self.assertEqual(log[0]["agent"], "random_agent")
            async with http.get(f"{self.gw.url}api/batches/{bid}/files/../../x") as r:
                self.assertEqual(r.status, 404)
        await self.replay_ok(self.tmp / "agent" / bid / b["episodes"][1]["dir"])

    async def test_sweep_from_the_web_api(self):
        import aiohttp
        start = {"page_id": self.page.page_id, "agent": "random_agent", "tasks": ["test_room", "r1_sliders"],
                 "grid": {}, "runs": 2, "seed": 7, "speed": 30}
        async with aiohttp.ClientSession() as http:
            for bad in ({"tasks": ["nope"]}, {"grid": {"frames": [2]}}, {"runs": 0}):
                async with http.post(f"{self.gw.url}api/sweeps", json={**start, **bad}) as r:
                    self.assertEqual(r.status, 400, bad)
            async with http.post(f"{self.gw.url}api/sweeps", json=start) as r:
                self.assertEqual(r.status, 200)
                sid = (await r.json())["id"]
            async with http.post(f"{self.gw.url}api/batches", json={**start, "task": "test_room"}) as r:
                self.assertEqual(r.status, 409, "the page is busy with the sweep")

            async def poll():
                while True:
                    async with http.get(f"{self.gw.url}api/sweeps/{sid}") as r:
                        s = await r.json()
                    if s["status"] != "running":
                        return s
                    running = [b for b in s["batches"] if b["status"] == "running"]
                    self.assertLessEqual(len(running), 1)
                    await asyncio.sleep(0.1)
            s = await asyncio.wait_for(poll(), 30)
            self.assertEqual(s["status"], "done", s["error"])
            self.assertEqual([i["status"] for i in s["items"]], ["done", "done"])
            self.assertEqual([b["task"] for b in s["batches"]], ["test_room", "r1_sliders"])
            for b in s["batches"]:
                self.assertEqual((b["sweep"], b["seed"], len(b["episodes"])), (sid, 7, 2))
                self.assertEqual(b["summary"]["stats_version"], 1)
            async with http.get(f"{self.gw.url}api/sweeps") as r:
                self.assertEqual([x["id"] for x in await r.json()], [sid])

    async def test_stop_a_sweep(self):
        import aiohttp
        start = {"page_id": self.page.page_id, "agent": "random_agent", "tasks": ["test_room", "r1_sliders"],
                 "grid": {}, "runs": 3, "seed": 1, "speed": 1}
        async with aiohttp.ClientSession() as http:
            async with http.post(f"{self.gw.url}api/sweeps", json=start) as r:
                sid = (await r.json())["id"]
            await asyncio.sleep(0.5)
            async with http.post(f"{self.gw.url}api/sweeps/{sid}/stop") as r:
                self.assertEqual(r.status, 200)
            async with http.get(f"{self.gw.url}api/sweeps/{sid}") as r:
                s = await r.json()
        self.assertEqual(s["status"], "stopped")
        self.assertEqual([i["status"] for i in s["items"]], ["stopped", "waiting"])
        self.assertEqual(s["batches"][0]["status"], "stopped")
        self.assertFalse(self.page.busy)

    async def test_stop_a_batch(self):
        import aiohttp
        start = {"page_id": self.page.page_id, "agent": "random_agent", "task": "test_room", "runs": 5, "seed": 1}
        async with aiohttp.ClientSession() as http:
            async with http.post(f"{self.gw.url}api/batches", json=start) as r:
                bid = (await r.json())["id"]
            await asyncio.sleep(0.5)
            async with http.post(f"{self.gw.url}api/batches/{bid}/stop") as r:
                self.assertEqual(r.status, 200)
            b = await self.wait_batch(http, bid, timeout=5)
        self.assertEqual(b["status"], "stopped")
        self.assertEqual(b["episodes"], [])
        self.assertFalse(self.page.busy)
        await asyncio.wait_for(self.page.wait_end(), 5)
        self.assertEqual(self.page.end["reason"], "aborted")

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
