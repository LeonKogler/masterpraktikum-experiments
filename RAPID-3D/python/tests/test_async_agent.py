"""The asynchronous VLM agent with a scripted model and a fake page (no API calls)."""

import asyncio
import unittest

from rapid3d.gateway import Frame
from rapid3d.vlm.async_agent import make_async_agent
from rapid3d.vlm.frames import FrameSpec
from rapid3d.vlm.models import FAST

SPEED = 4
KEYS = {"w": "move forward", "s": "move backward", "a": "move left", "d": "move right"}
INFO = {"seed": 1, "speed": SPEED, "task": {"id": "test_room", "sentence": "Walk onto the green field.", "keys": KEYS}}


class FakePage:
    """Ticks from the wall clock at 60 * SPEED ticks per second, like the live clock."""

    def __init__(self):
        self.t0 = asyncio.get_running_loop().time()
        self.acts, self.logs, self.frames = [], [], 0

    def tick(self) -> int:
        return round((asyncio.get_running_loop().time() - self.t0) * 60 * SPEED)

    async def observe(self, sample=False):
        self.frames += 1
        t = self.tick()
        return Frame(self.frames - 1, t, round(t * 1000 / 60), b"\x89PNG fake", None)

    async def act(self, keys=(), yaw=0, pitch=0):
        applies = self.tick() + 1
        self.acts.append((sorted(keys), yaw, pitch, applies))
        return applies

    async def log(self, event):
        self.logs.append(event)
        return self.tick()


class ScriptedModel:
    def __init__(self, answers, latency_ms):
        self.answers, self.latency_ms, self.calls = answers, latency_ms, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    async def complete(self, messages):
        self.calls.append(messages)
        await asyncio.sleep(self.latency_ms / 1000 / SPEED)
        text = self.answers[(len(self.calls) - 1) % len(self.answers)]
        return {"ok": True, "latency_s": self.latency_ms / 1000, "answer": text}


async def run(answers, latency_ms, n_calls):
    model = ScriptedModel(answers, latency_ms)
    page = FakePage()
    play = make_async_agent(FAST, FrameSpec(1, 1), client=lambda s: model, first_latency_s=latency_ms / 1000)
    task = asyncio.create_task(play(page, INFO))
    while len(model.calls) < n_calls:
        await asyncio.sleep(0.005)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    return page, model


def texts(messages):
    return [p["text"] for p in messages[1]["content"] if p["type"] == "text"]


class AsyncAgent(unittest.IsolatedAsyncioTestCase):
    async def test_new_answer_cuts_the_running_chunk(self):
        page, model = await run(['{"actions": [["w", 3000]], "memory": null}'], latency_ms=600, n_calls=6)
        chunks = [e for e in page.logs if e["type"] == "chunk"]
        self.assertGreaterEqual(len(chunks), 4)
        self.assertTrue(all(c["planned_ticks"] == 60 and c["cut"] for c in chunks), "cut at the 1 s budget")
        for a, b in zip(chunks, chunks[1:]):
            gap = b["start_tick"] - a["start_tick"]
            self.assertTrue(34 <= gap <= 41, f"next chunk starts after one answer (36 ticks), not after 60: {gap}")
        first = next(i for i, x in enumerate(page.acts) if x[0])
        self.assertEqual({tuple(x[0]) for x in page.acts[first:]}, {("w",)}, "keys never released between chunks")
        calls = [e for e in page.logs if e["type"] == "model_call"]
        for a, b in zip(calls, calls[1:]):
            gap = b["frame_tick"] - a["frame_tick"]
            self.assertTrue(36 <= gap <= 41, f"the next call starts right after an answer (36 ticks): {gap}")
        self.assertEqual(calls[0]["expected_meanwhile"], [["wait", 600]])
        for c in calls[2:]:
            (kind, ms), = c["expected_meanwhile"]
            self.assertEqual(kind, "w")
            self.assertTrue(550 <= ms <= 650, ms)
        t = texts(model.calls[3])
        self.assertRegex(t[0], r'expected about \d+ ms after this image; until then these actions run: \[\["w", \d+\]\]\.')
        older, newer = t[1].split("\n- ")[1:]
        self.assertRegex(older, r"then ran for \d+ ms \(replaced by your next answer\)")
        self.assertIn("started then and is still running", newer)

    async def test_slow_model_releases_the_keys(self):
        page, model = await run(['{"actions": [["w", 3000]], "memory": null}'], latency_ms=1500, n_calls=4)
        first = next(i for i, x in enumerate(page.acts) if x[0])
        self.assertIn([], [x[0] for x in page.acts[first:]], "keys are released when the chunk ends before the answer")
        calls = [e for e in page.logs if e["type"] == "model_call"]
        m = calls[2]["expected_meanwhile"]
        self.assertEqual([k for k, _ in m], ["w", "wait"])
        self.assertTrue(950 <= m[0][1] <= 1000 and 450 <= m[1][1] <= 550, m)
        self.assertRegex(texts(model.calls[3])[1], r"then ran for \d+ ms \(cut off at 1000 ms\)")

    async def test_invalid_answer_keeps_the_chunk_running(self):
        answers = ['{"actions": [["w", 200]], "memory": "go"}', "not json", '{"actions": [["d", 400]], "memory": null}']
        page, model = await run(answers, latency_ms=300, n_calls=4)
        t3, t4 = texts(model.calls[2]), texts(model.calls[3])
        self.assertRegex(t3[1], r'\[\["w", 200\]\] then ran for \d+ ms \(finished\)')
        self.assertRegex(t4[1], r"Your answer to it came \d+ ms later and was invalid \(no JSON object, only text\), so nothing changed\.")
        self.assertIn("Your memory: go", t4)
        first = next(i for i, x in enumerate(page.acts) if x[0])
        self.assertEqual([x[0] for x in page.acts[first:first + 3]], [["w"], [], ["d"]],
                         "w ran to its end and was released; the invalid answer did not stop it")


if __name__ == "__main__":
    unittest.main()
