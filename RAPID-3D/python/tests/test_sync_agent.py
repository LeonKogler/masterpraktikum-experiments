"""The synchronous VLM agent with a scripted model and a fake page (no API calls)."""

import asyncio
import json
import unittest

from rapid3d.gateway import Frame
from rapid3d.vlm.frames import FrameSpec
from rapid3d.vlm.models import FAST, SLOW
from rapid3d.vlm.sync_agent import make_sync_agent

SPEED = 20
INFO = {"seed": 1, "speed": SPEED,
        "task": {"id": "test_room", "sentence": "Walk onto the green field on the floor.",
                 "keys": {"w": "move forward", "s": "move backward", "a": "move left", "d": "move right"}}}


class FakePage:
    """Ticks from the wall clock at 60 * SPEED ticks per second, like the live clock."""

    def __init__(self):
        self.t0 = asyncio.get_running_loop().time()
        self.acts, self.logs, self.frames, self.applies = [], [], 0, []

    def tick(self) -> int:
        return round((asyncio.get_running_loop().time() - self.t0) * 60 * SPEED)

    async def observe(self, sample=False):
        self.frames += 1
        t = self.tick()
        return Frame(self.frames - 1, t, round(t * 1000 / 60), b"\x89PNG fake", None)

    async def act(self, keys=(), yaw=0, pitch=0):
        applies = self.tick() + 1
        self.acts.append((sorted(keys), yaw, pitch))
        self.applies.append(applies)
        return applies

    async def log(self, event):
        self.logs.append(event)
        return self.tick()


ANSWERS = [
    '{"actions": [["turn", 45, 0], ["w", 3000]], "memory": "goal is right"}',   # longer than 1 s: cut
    'I will walk forward.',                                                     # invalid
    '{"actions": [["w", 300]], "memory": null}',
]


class ScriptedModel:
    def __init__(self, spec):
        self.spec, self.calls = spec, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    async def complete(self, messages):
        self.calls.append(messages)
        await asyncio.sleep(0.6 / SPEED)                     # "thinks" 600 ms of game time
        text = ANSWERS[min(len(self.calls) - 1, len(ANSWERS) - 1)]
        return {"ok": True, "latency_s": 0.6, "answer": text, "cost_usd": 0.0001}


async def run_turns(spec, n_calls):
    models = []

    def client(s):
        models.append(ScriptedModel(s))
        return models[-1]

    page = FakePage()
    task = asyncio.create_task(make_sync_agent(spec, FrameSpec(1, 1), client=client)(page, INFO))
    while not models or len(models[0].calls) < n_calls:
        await asyncio.sleep(0.005)
    task.cancel()
    return page, models[0]


def texts(messages):
    return [p["text"] for p in messages[1]["content"] if p["type"] == "text"]


class SyncAgent(unittest.IsolatedAsyncioTestCase):
    def test_budgets_from_e0(self):
        self.assertEqual(FAST.budget_ms, 1000)
        self.assertEqual(SLOW.budget_ms, 4000)

    async def test_turns(self):
        page, model = await run_turns(FAST, 4)
        first, second, third, fourth = model.calls[:4]
        self.assertIn("at most 1000 ms in total", first[0]["content"])
        self.assertIn("Each turn you get the newest image.", first[0]["content"])
        for c in (first, third, fourth):
            self.assertEqual(sum(p["type"] == "image_url" for p in c[1]["content"]), 1, "one image per call")
        self.assertEqual(texts(first)[1], "Your last turns: none yet.")

        t = texts(second)
        self.assertRegex(t[1], r'^Your last turns \(oldest first\):\n- \d+ ms ago you looked\. Then you thought for \d+ ms, '
                               r'pressing nothing, and \[\["turn", 45, 0\], \["w", 3000\]\] ran for \d+ ms \(cut off at 1000 ms\)\.$')
        ran = int(t[1].split("ran for ")[1].split(" ms")[0])
        self.assertAlmostEqual(ran, 1000, delta=60, msg="the list is cut at the budget")
        self.assertIn("Your memory: goal is right", t)
        self.assertIn("(newest). Your last answer took", t[0])

        t = texts(third)
        self.assertEqual(t[1].count("\n- "), 2, "the last two turns")
        self.assertIn("your answer was invalid (no JSON object, only text), so nothing ran.", t[1])
        self.assertIn("Your memory: goal is right", t, "an invalid answer keeps the memory")

        self.assertEqual(page.acts[:3], [(["w"], 45, 0), ([], 0, 0), ([], 0, 0)])  # cut list, release; invalid: nothing
        calls = [e for e in page.logs if e["type"] == "model_call"]
        self.assertEqual([c["valid"] for c in calls[:3]], [True, False, True])
        self.assertTrue(all("data:image" not in json.dumps(c["prompt"]) for c in calls), "no image data in the log")
        cfg = page.logs[0]
        self.assertEqual((cfg["type"], cfg["budget_ms"], cfg["model_id"]), ("agent_config", 1000, "google/gemma-4-31b-it"))

    async def test_frame_after_a_final_turn_shows_the_turn(self):
        global ANSWERS
        saved, ANSWERS = ANSWERS, ['{"actions": [["turn", 90, 0]], "memory": null}']
        try:
            page, model = await run_turns(FAST, 6)
        finally:
            ANSWERS = saved
        frame_ticks = [e["frame_tick"] for e in page.logs if e["type"] == "model_call"]
        for applied, next_frame in zip(page.applies, frame_ticks[1:]):
            self.assertGreaterEqual(next_frame, applied, "the frame after a turn-only answer shows the turn")

    async def test_slow_agent_differs_only_in_model_and_budget(self):
        page, model = await run_turns(SLOW, 2)
        self.assertIn("at most 4000 ms in total", model.calls[0][0]["content"])
        t = texts(model.calls[1])
        ran = int(t[1].split("ran for ")[1].split(" ms")[0])
        self.assertAlmostEqual(ran, 3000, delta=60, msg="3 s fit into the 4 s budget")
        self.assertNotIn("cut off", t[1])
        self.assertEqual(page.logs[0]["model_id"], "openai/gpt-6-luna")


if __name__ == "__main__":
    unittest.main()
