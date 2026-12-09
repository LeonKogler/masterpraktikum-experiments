"""The harness's action check must agree with the platform on spec/action_cases.json."""

import json
import unittest
from pathlib import Path

from rapid3d.actions import check_actions, parse_answer

SPEC = json.loads((Path(__file__).resolve().parents[2] / "spec" / "action_cases.json").read_text())
KEYS = SPEC["keys"]


class SharedCases(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
