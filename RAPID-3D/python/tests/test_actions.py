"""The agent-side action check (action_cases.json), the answer parser and run_actions."""

import json
import unittest
from pathlib import Path

import asyncio

from rapid3d.vlm.actions import actions_between, check_actions, parse_answer, run_actions

SPEC = json.loads((Path(__file__).with_name("action_cases.json")).read_text())
KEYS = SPEC["keys"]


class ActionCases(unittest.TestCase):
    def test_cases(self):
        for c in SPEC["cases"]:
            with self.subTest(actions=c["actions"]):
                err = check_actions(c["actions"], KEYS)
                self.assertEqual(err is None, c["valid"], err)
                if "error" in c:
                    self.assertEqual(err, c["error"])
                if "error_starts" in c:
                    self.assertTrue(err.startswith(c["error_starts"]), err)


class Answers(unittest.TestCase):
    def test_single(self):
        obj, err, _ = parse_answer("single", '{"actions": [["w", 400]], "memory": null}', KEYS)
        self.assertIsNone(err)
        self.assertEqual(obj["actions"], [["w", 400]])

    def test_fence_and_think_are_noted(self):
        _, err, notes = parse_answer("single", '<think>hm</think>```json\n{"actions": [["w", 400]]}\n```', KEYS)
        self.assertIsNone(err)
        self.assertTrue(notes["fenced"])
        self.assertIn("think_chars", notes)

    def test_text_around(self):
        _, err, _ = parse_answer("single", 'Sure! {"actions": [["w", 400]]}', KEYS)
        self.assertTrue(err.startswith("text around the JSON object"))

    def test_fast_help_flag(self):
        self.assertIsNone(parse_answer("fast", '{"actions": [["w", 400]], "help": true}', KEYS)[1])
        self.assertEqual(parse_answer("fast", '{"actions": [["w", 400]], "help": "yes"}', KEYS)[1],
                         '"help" must be true or false')

    def test_slow(self):
        self.assertIsNone(parse_answer("slow", '{"subgoal": "walk to the door", "memory": null}', KEYS)[1])
        self.assertEqual(parse_answer("slow", '{"subgoal": " "}', KEYS)[1], '"subgoal" is missing or empty')


class FakePage:
    def __init__(self):
        self.calls = []

    async def act(self, keys=(), yaw=0, pitch=0):
        self.calls.append((list(keys), yaw, pitch, asyncio.get_running_loop().time()))
        return 0


class RunActions(unittest.IsolatedAsyncioTestCase):
    async def test_order_turns_and_timing(self):
        page = FakePage()
        await run_actions(page, [["turn", -30, 5], ["turn", 10, 0], ["w+d", 400], ["wait", 100], ["turn", 7, 0]],
                          speed=4)
        self.assertEqual([c[:3] for c in page.calls], [(["w", "d"], -20, 5), ([], 0, 0), ([], 7, 0)])
        t = [c[3] - page.calls[0][3] for c in page.calls]
        self.assertAlmostEqual(t[1], 24 / 60 / 4, delta=0.02)    # 400 ms = 24 ticks, at speed 4
        self.assertAlmostEqual(t[2], 30 / 60 / 4, delta=0.02)

    async def test_time_budget_cuts_the_list(self):
        page = FakePage()
        r = await run_actions(page, [["w", 800], ["turn", 10, 0], ["d", 800], ["turn", 5, 0], ["a", 100]],
                              speed=10, max_ms=1000)
        self.assertEqual([c[:3] for c in page.calls], [(["w"], 0, 0), (["d"], 10, 0), ([], 0, 0)])
        self.assertEqual((r["ticks"], r["cut"]), (60, True))
        self.assertAlmostEqual(page.calls[2][3] - page.calls[0][3], 60 / 60 / 10, delta=0.02)
        r = await run_actions(FakePage(), [["w", 500], ["turn", 5, 0]], max_ms=1000, speed=10)
        self.assertEqual((r["ticks"], r["cut"]), (30, False))

    async def test_short_presses_last_one_tick(self):
        page = FakePage()
        await run_actions(page, [["w", 1]], speed=1)
        self.assertAlmostEqual(page.calls[1][3] - page.calls[0][3], 1 / 60, delta=0.01)


class Between(unittest.TestCase):
    L = [["turn", -30, 0], ["w", 400], ["w+d", 200], ["turn", 10, 0], ["wait", 300]]

    def test_window(self):
        # the head turn applied at the start (tick 0) and is already done; after the list, nothing is pressed
        self.assertEqual(actions_between(self.L, 0, 60), [["w", 400], ["w+d", 200], ["turn", 10, 0], ["wait", 400]])
        self.assertEqual(actions_between(self.L, 12, 30), [["w", 200], ["w+d", 100]])
        self.assertEqual(actions_between([], 0, 45), [["wait", 750]])

    def test_budget_cut(self):
        self.assertEqual(actions_between(self.L, 0, 60, max_ms=500), [["w", 400], ["w+d", 100], ["wait", 500]])
        # a turn after a press cut at the budget does not run (as in run_actions)
        self.assertEqual(actions_between([["w", 1000], ["turn", 10, 0], ["w", 500]], 0, 90, max_ms=1000),
                         [["w", 1000], ["wait", 500]])
        # a turn at the end of an uncut list goes out with the release
        self.assertEqual(actions_between([["w", 500], ["turn", 10, 0]], 0, 60, max_ms=1000),
                         [["w", 500], ["turn", 10, 0], ["wait", 500]])


if __name__ == "__main__":
    unittest.main()
