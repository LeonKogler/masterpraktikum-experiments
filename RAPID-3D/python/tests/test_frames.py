"""Images spaced in time (frames.py), the agents with frame options (ablation.py) and the batch
statistics (stats.py), without a browser."""

import asyncio
import unittest

from rapid3d.agents import discover, params_tag
from rapid3d.gateway import Frame
from rapid3d.stats import describe, episode_metrics, quantile, summarize, wilson
from rapid3d.vlm.ablation import make_agent
from rapid3d.vlm.frames import FrameBuffer, FrameSpec
from rapid3d.vlm.models import FAST
from tests import test_async_agent, test_sync_agent


def frame(i: int, tick: int) -> Frame:
    return Frame(i, tick, round(tick * 1000 / 60), b"png", None)


class Buffer(unittest.TestCase):
    def test_spec(self):
        self.assertEqual([FrameSpec(4, s).sample_ticks for s in (0.25, 0.5, 1, 2, 4)], [5, 10, 20, 30, 30])
        self.assertEqual(FrameSpec(4, 0.25).spacing_ms, 250)
        with self.assertRaises(ValueError):
            FrameSpec(0, 1)

    def test_pick_spaced_frames(self):
        b = FrameBuffer(None, FrameSpec(4, 1))                 # 60 ticks apart, a frame every 20
        for i, t in enumerate(range(0, 400, 20)):
            b.add(frame(i, t))
        got = b.pick(frame(99, 401))
        self.assertEqual([f.tick for f in got], [220, 280, 340, 401])
        self.assertEqual(got[-1].frame_id, 99, "the newest last")

    def test_fewer_frames_at_the_start(self):
        b = FrameBuffer(None, FrameSpec(4, 1))
        b.add(frame(0, 0))
        b.add(frame(1, 20))
        self.assertEqual([f.tick for f in b.pick(frame(2, 70))], [20, 70])
        self.assertEqual([f.tick for f in FrameBuffer(None, FrameSpec(1, 1)).pick(frame(0, 70))], [70])

    def test_a_missing_frame_is_left_out(self):
        b = FrameBuffer(None, FrameSpec(3, 1))
        for i, t in enumerate([0, 20, 40, 200, 220]):        # nothing near 240 - 60 = 180? 200 is within 20
            b.add(frame(i, t))
        self.assertEqual([f.tick for f in b.pick(frame(9, 240))], [200, 240], "120 has no frame within 20 ticks")

    def test_per_turn(self):
        b = FrameBuffer(None, FrameSpec(3, None))
        self.assertEqual(FrameSpec(3, None).public()["spacing_s"], "turns")
        got = [[f.frame_id for f in b.pick(frame(i, i * 50))] for i in range(4)]
        self.assertEqual(got, [[0], [0, 1], [0, 1, 2], [1, 2, 3]], "the last calls' frames, newest last")

    def test_old_frames_are_dropped(self):
        b = FrameBuffer(None, FrameSpec(2, 0.5))              # keeps 30 + 2*10 ticks
        for i, t in enumerate(range(0, 1000, 10)):
            b.add(frame(i, t))
        self.assertGreaterEqual(min(f.tick for f in b.frames), 990 - 50)


class AgentsWithFrames(unittest.IsolatedAsyncioTestCase):
    async def test_sync_agent_gets_spaced_images(self):
        from rapid3d.vlm.sync_agent import make_sync_agent
        test_sync_agent.SPEED = 20
        models = []

        def client(s):
            models.append(test_sync_agent.ScriptedModel(s))
            return models[-1]

        page = test_sync_agent.FakePage()
        page.saved = []
        page.save_frame = page.saved.append
        task = asyncio.create_task(make_sync_agent(FAST, FrameSpec(4, 0.25), client=client)(page, test_sync_agent.INFO))
        while not models or len(models[0].calls) < 4:
            await asyncio.sleep(0.005)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        system = models[0].calls[0][0]["content"]
        self.assertIn("up to 4 images taken about 250 ms apart", system)
        last = models[0].calls[3][1]["content"]
        self.assertEqual(sum(p["type"] == "image_url" for p in last), 4)
        texts = [p["text"] for p in last if p["type"] == "text"]
        ages = [int(t.split(", ")[1].split(" ms")[0]) for t in texts if t.startswith("Image ")]
        self.assertEqual(ages[-1], 0)
        for a, b in zip(ages, ages[1:]):
            self.assertAlmostEqual(a - b, 250, delta=100, msg=f"ages {ages}")
        self.assertTrue(any(t.startswith("Your last turns (oldest first):\n- ") for t in texts))
        cfg = page.logs[0]
        self.assertEqual((cfg["prompt_version"], cfg["frames"]["count"]), ("sync-frames-1", 4))
        call = [e for e in page.logs if e["type"] == "model_call"][2]
        self.assertEqual(len(call["images"]), 4)
        self.assertTrue({i for i in call["images"]} <= {f.frame_id for f in page.saved}, "images are saved")

    async def test_sync_agent_per_turn_images(self):
        from rapid3d.vlm.sync_agent import make_sync_agent
        test_sync_agent.SPEED = 20
        models = []

        def client(s):
            models.append(test_sync_agent.ScriptedModel(s))
            return models[-1]

        page = test_sync_agent.FakePage()
        samples = []
        observe = page.observe

        async def watched(sample=False):
            samples.append(sample)
            return await observe(sample)
        page.observe = watched
        task = asyncio.create_task(make_sync_agent(FAST, FrameSpec(3, None), client=client)(page, test_sync_agent.INFO))
        while not models or len(models[0].calls) < 4:
            await asyncio.sleep(0.005)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.assertIn("the images taken at the start of your last 2 turns", models[0].calls[0][0]["content"])
        self.assertEqual([sum(p["type"] == "image_url" for p in c[1]["content"]) for c in models[0].calls[:4]], [1, 2, 3, 3])
        calls = [e for e in page.logs if e["type"] == "model_call"]
        self.assertEqual(calls[2]["images"], [calls[0]["frame_id"], calls[1]["frame_id"], calls[2]["frame_id"]])
        self.assertNotIn(True, samples, "no background frames per turn")
        self.assertEqual(page.logs[0]["frames"]["spacing_s"], "turns")

    async def test_async_agent_with_one_image(self):
        from rapid3d.vlm.async_agent import make_async_agent
        model = test_async_agent.ScriptedModel(['{"actions": [["w", 500]], "memory": null}'], 200)
        page = test_async_agent.FakePage()
        samples = []
        observe = page.observe

        async def watched(sample=False):
            samples.append(sample)
            return await observe(sample)
        page.observe = watched
        task = asyncio.create_task(make_async_agent(FAST, FrameSpec(1, 1), client=lambda s: model,
                                                    first_latency_s=0.2)(page, test_async_agent.INFO))
        while len(model.calls) < 3:
            await asyncio.sleep(0.005)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.assertIn("Each turn you get the newest image. You are also told", model.calls[0][0]["content"])
        content = model.calls[2][1]["content"]
        self.assertEqual(sum(p["type"] == "image_url" for p in content), 1)
        self.assertIn("until then these actions run", content[0]["text"])
        self.assertIn("Your answer to it came", [p for p in content if p["type"] == "text"][1]["text"])
        self.assertNotIn(True, samples, "no background frames for a single image")

    async def test_params(self):
        a = discover()["fast_agent"]
        self.assertIsNone(a.error)
        self.assertEqual(a.check_params({"frames": "4", "spacing_s": "0.5"}), {"mode": "sync", "frames": 4, "spacing_s": 0.5})
        self.assertEqual(a.check_params({}), {"mode": "sync", "frames": 3, "spacing_s": "turns"}, "default: the first agents' images")
        self.assertEqual(params_tag(a.check_params({"mode": "async", "spacing_s": 1})), "async_frames3_spacing1")
        for bad in ({"frames": 5}, {"mode": "both"}, {"colour": "red"}):
            with self.assertRaises(ValueError):
                a.check_params(bad)
        self.assertEqual([p["name"] for p in a.public()["params"]], ["mode", "frames", "spacing_s"])
        self.assertIsNone(discover()["slow_agent"].error)

    async def test_frames_agent_uses_the_params(self):
        seen = []

        class Model(test_async_agent.ScriptedModel):
            async def complete(self, messages):
                seen.append(messages)
                raise asyncio.CancelledError
        import rapid3d.vlm.ablation as ab
        old = ab.make_sync_agent, ab.make_async_agent
        made = []
        ab.make_sync_agent = lambda spec, frames: made.append(("sync", frames)) or (lambda p, i: asyncio.sleep(0))
        ab.make_async_agent = lambda spec, frames: made.append(("async", frames)) or (lambda p, i: asyncio.sleep(0))
        try:
            play = make_agent(FAST)
            await play(None, {"params": {"mode": "async", "frames": 6, "spacing_s": 2}})
            await play(None, {"params": {"mode": "sync", "frames": 1, "spacing_s": 0.25}})
            await play(None, {"params": {"mode": "sync", "frames": 3, "spacing_s": "turns"}})
        finally:
            ab.make_sync_agent, ab.make_async_agent = old
        self.assertEqual(made, [("async", FrameSpec(6, 2.0)), ("sync", FrameSpec(1, 0.25)), ("sync", FrameSpec(3, None))])


class Stats(unittest.TestCase):
    def test_numbers(self):
        lo, hi = wilson(5, 10)
        self.assertAlmostEqual(lo, 0.2366, places=3)
        self.assertAlmostEqual(hi, 0.7634, places=3)
        self.assertEqual(wilson(0, 10)[0], 0.0)
        self.assertAlmostEqual(quantile([1, 2, 3, 4], 0.9), 3.7)
        d = describe([1, 2, 3, 4])
        self.assertEqual((d["n"], d["mean"], d["median"], d["min"], d["max"]), (4, 2.5, 2.5, 1, 4))
        self.assertAlmostEqual(d["sd"], 1.291, places=3)
        self.assertTrue(1 <= d["ci95"][0] < 2.5 < d["ci95"][1] <= 4)
        self.assertEqual(describe([1, 2, 3, 4]), d, "the bootstrap is deterministic")
        self.assertIsNone(describe([]))

    def test_episode_metrics(self):
        call = lambda ok, lat, why=None: {"type": "agent", "tick": 0, "event": {  # noqa: E731
            "type": "model_call", "valid": ok, "invalid_reason": why, "latency_s": lat, "images": [1, 2],
            "prompt_tokens": 100, "completion_tokens": 10, "cost_usd": 0.001}}
        log = [{"type": "input", "tick": 10, "keys": ["w"]}, {"type": "input", "tick": 40, "keys": []},
               {"type": "input", "tick": 70, "keys": ["a"]}, {"type": "milestone", "tick": 50, "k": 1},
               {"type": "frame", "tick": 5, "frame_id": 0, "sample": True},
               call(True, 0.5), call(False, 0.7, "call failed: HTTP 500")]
        m = episode_metrics(log, {"tick": 100})
        self.assertEqual(m["milestone_ticks"], {"1": 50})
        self.assertAlmostEqual(m["held_share"], 0.6)
        self.assertEqual((m["calls"], m["invalid_calls"], m["failed_calls"], m["frames_sampled"]), (2, 1, 1, 1))
        self.assertEqual((m["prompt_tokens"], m["images_per_call"], m["latencies_s"]), (200, 2, [0.5, 0.7]))
        self.assertAlmostEqual(m["cost_usd"], 0.002)

    def test_summary(self):
        eps = [
            {"reason": "success", "success": True, "time_ms": 20000, "progress": 1.0, "hits": 0, "deaths": 0,
             "milestone_ticks": {"1": 300, "2": 600, "3": 900, "4": 1200}, "calls": 10, "latencies_s": [1, 2],
             "invalid_calls": 1, "cost_usd": 0.01, "images_per_call": 3, "held_share": 0.5},
            {"reason": "time_limit", "success": False, "time_ms": 120000, "progress": 0.5, "hits": 4, "deaths": 0,
             "milestone_ticks": {"1": 600, "2": 1800}, "calls": 30, "latencies_s": [3], "invalid_calls": 0,
             "cost_usd": 0.03, "images_per_call": 3, "held_share": 0.3},
            {"reason": "aborted", "success": False, "time_ms": 1000, "progress": 0, "hits": 0, "deaths": 0},
        ]
        s = summarize(eps, 4)
        self.assertEqual((s["episodes"], s["successes"], s["success_rate"]), (2, 1, 0.5))
        self.assertEqual(s["progress"]["mean"], 0.75)
        self.assertEqual(s["hits"]["max"], 4)
        self.assertEqual([r["episodes"] for r in s["milestones"]["reached"]], [2, 2, 1, 1])
        self.assertEqual(s["milestones"]["reached"][0]["time_ms"]["median"], 7500)
        self.assertEqual(s["milestones"]["ended_with"], [0, 0, 1, 0, 1])
        self.assertEqual((s["model"]["calls"], s["model"]["latency_s"]["median"], s["model"]["invalid_share"]), (40, 2, 0.025))
        self.assertAlmostEqual(s["model"]["cost_usd_total"], 0.04)
        self.assertIsNone(summarize([], 4)["progress"])


if __name__ == "__main__":
    unittest.main()
