# E0 experiment data

Everything the E0 measurement sends to the models. How to run the measurement: `../README.md`.

| Folder | Content |
|---|---|
| `tasks/test_room/task.json` | the stand-in task: white 8 × 8 m room, green 1.6 m square on the floor, "Walk onto the green field on the floor.", keys w/a/s/d, 60 Hz |
| `tasks/test_room/demo_move.json` | scripted sequential run of 60 looks (seeded random walk; written by `../scripts/make_demo_run.py`) |
| `scene/test_room.html` | three.js scene: `?save=1` plays the run and records one 768×432 frame per look; `?load=1` only renders at 60 Hz as GPU load for local runs |
| `frames/test_room/` | the 60 recorded frames + `frames.json` (tick, time, age, position, view, distance to the goal, and after each frame the thinking time, actions and how long they ran) |
| `prompts/` | the two prompt templates and one filled-in example of each |

The scene needs a local web server (it loads the task files and posts the frames):

```bash
python3 ../scripts/capture_server.py --port 8765   # from E0/experiments; or from E0: python3 scripts/capture_server.py
```

then open `http://localhost:8765/scene/test_room.html?save=1` (record) or `?load=1` (GPU load)
in Chrome or Safari. The page loads three.js r160 from jsDelivr, so it needs internet.

To record a different run: change `LOOKS` or `SEED` in `../scripts/make_demo_run.py`, run it,
open the page with `?save=1`, then rebuild the prompt examples
(`uv run python scripts/build_prompt_examples.py` from `E0/`).
