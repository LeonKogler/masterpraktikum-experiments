"""Sweeps: the plan (every combination, canonical, no repeats) without a browser; running one
through the web API with the headless page is in test_gateway.py."""

import unittest

from rapid3d.agents import discover
from rapid3d.sweep import parse_grid, plan


class Plan(unittest.TestCase):
    def test_grid(self):
        a = discover()["gemma4_31b"]
        items = plan(a, {"frames": ["1", "2", "4"], "spacing_s": ["turns", "0.5", "1"]}, ["r3_barrels", "r4_gates"])
        settings = [i["params"] for i in items[::2]]
        self.assertEqual(len(settings), 7, "frames 1 runs once, whatever the spacing")
        self.assertEqual(settings[0], {"mode": "sync", "frames": 1, "spacing_s": "turns"})
        self.assertIn({"mode": "sync", "frames": 4, "spacing_s": 0.5}, settings)
        self.assertEqual([i["task"] for i in items[:4]], ["r3_barrels", "r4_gates"] * 2, "the tasks of a setting together")
        self.assertTrue(all(i["status"] == "waiting" and i["batch"] is None for i in items))

    def test_errors(self):
        a = discover()["gemma4_31b"]
        for grid, tasks in (({"frames": ["5"]}, ["r3_barrels"]), ({"colour": ["red"]}, ["r3_barrels"]),
                            ({"frames": []}, ["r3_barrels"]), ({"frames": ["2"]}, [])):
            with self.assertRaises(ValueError):
                plan(a, grid, tasks)

    def test_agent_without_options(self):
        items = plan(discover()["random_agent"], {}, ["test_room", "r1_sliders"])
        self.assertEqual([(i["params"], i["task"]) for i in items], [({}, "test_room"), ({}, "r1_sliders")])

    def test_parse_grid(self):
        self.assertEqual(parse_grid(["frames=1,2", "mode=sync"]), {"frames": ["1", "2"], "mode": ["sync"]})


if __name__ == "__main__":
    unittest.main()
