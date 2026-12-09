# RAPID-3D

**R**eflex **A**nd **P**lanning **I**n **D**ynamic worlds: a first-person 3D benchmark in the
browser in which the world never pauses. This folder holds the platform: the live clock, the
action format, the executor, the agent interface (a Python gateway), and a web app in which
humans can play the same tasks for the human baseline.

There are no benchmark tasks yet. The only task is the E0 test room (`test_room`), listed
under "Platform tests".

## Quick start

```bash
cd web && npm install && npm run build          # once, and after every change to web/src
cd ../python && uv sync                          # once
uv run python -m rapid3d.serve                   # http://127.0.0.1:8780/
```

- **Human play:** open http://127.0.0.1:8780/, enter a participant id, pick a task and a seed,
  press Play. Each finished episode is saved to `runs/human/<participant>/<task>/`.
- **Agent:** `uv run python -m rapid3d.demo_agent`, then open http://127.0.0.1:8780/#/agent.
  The demo agent replays E0's recorded thinking times and action lists in the sequential
  mode. Logs and frames go to `runs/agent/<time>_<task>_seed<k>/`.
- **Development:** `npm run dev` in `web/` serves the app with live reload on :5173 and
  forwards `/api` and `/ws` to a gateway on :8780.

## Layout

| Path | What it is |
|---|---|
| `web/src/platform/` | the platform, in TypeScript: `constants.ts` (60 Hz, 768×432, at most 4 actions), `actions.ts` (action format), `executor.ts`, `episode.ts`, `clock.ts` (live clock), `log.ts`, `replay.ts`, `renderer.ts`, `session.ts` (agent protocol, page side), `task.ts` (task interface), `player.ts` (first-person walker), `rng.ts` (seeded random numbers) |
| `web/src/tasks/<id>/task.ts` | one task per folder; found automatically |
| `web/src/app/` | the web app: task list, human play, agent mode |
| `web/test/` | Node tests (`npm test`) |
| `web/scripts/replay.ts` | replays a logged episode and checks that it ends in the same state |
| `python/rapid3d/gateway.py` | the gateway that agents use (Python side of the interface) |
| `python/rapid3d/actions.py` | the action check and model-answer parser on the harness side |
| `python/rapid3d/demo_agent.py` | scripted agent that uses every part of the interface |
| `spec/action_cases.json` | action-format cases that the TypeScript and Python checks must both pass |
| `runs/` | output (not versioned) |

## How the platform works

**Live clock (R3).** The browser runs the world at a fixed 60 ticks per second of wall time.
It never waits for an agent or a player. If the browser falls behind (busy or hidden tab),
it simulates the missed ticks at once and logs a `lag` event. A world-speed multiplier
exists (`reset(..., speed=2)`); the experiments use 1.

**Action format** (proposal, "Interfaces"; the same rules as the E0 checker):

```json
[["turn", -30, 0], ["w", 400], ["w+d", 200], ["wait", 300]]
```

- `["<keys>", ms]` holds the keys for ms milliseconds, then releases them. Keys pressed together are joined with `+`.
- `["turn", yaw, pitch]` turns the view at once, in degrees. Negative yaw turns left, positive pitch looks up, and pitch stops at ±90.
- `["wait", ms]` presses nothing.
- A list holds 1 to 4 actions, and only the task's keys are allowed.

**Executor.** It turns an action list into key states and turns at exact ticks:

- A list sent between two ticks takes effect at the next tick.
- Durations are rounded to ticks, at least one tick (400 ms = 24 ticks).
- Turns at the head of the list are applied in the same tick as the first tick of the key press that follows them.
- A newer list replaces the rest of a running one.
- When a list has run out, nothing is held.
- An invalid list is logged as invalid and executed as no action: the running list is dropped.

**Agent interface (R4, R6).** The page connects to the gateway over a WebSocket. An agent calls:

| Call | Result |
|---|---|
| `await page.reset(task, seed)` | starts the episode at once; returns the task sentence, keys, frame size and time limit (what goes into the prompt) |
| `await page.observe()` | a frame taken now: `frame_id`, `tick`, `time_ms`, PNG bytes |
| `await page.act(actions)` | `valid`, `error`, `received_tick`, `applies_tick`, `ends_tick` |
| `await page.wait_actions_done(tick)` | waits until that list has run out (sequential mode) |
| `await page.log(event)` | adds e.g. a model call to the episode's log; returns the tick |
| `await page.episode_end()` | `reason` (success, time_limit, aborted), `tick`, `deaths` |

All calls can be in flight at the same time, so an agent can act while a model call is
pending. The agent never gets the world state: only frames, and the task info from
`reset`. Frames carry ticks; turning them into ages in ms for the prompt is the harness's
job (as in E0's `e0_prompts.py`).

**Log (R7).** There is one tick-stamped log per episode (`log.ts` lists the event types):

- every input that took effect;
- every action list, with its ticks and whether it was valid;
- every frame sent;
- the agent's own events;
- the task state every 60 ticks, and deaths;
- the end.

**Replay (R5).** A logged episode can be re-simulated from its inputs:
`node scripts/replay.ts ../runs/agent/<run>/log.json` (in `web/`).

## Adding a task

1. Create `web/src/tasks/<id>/task.ts` that default-exports a `TaskSpec` (`web/src/platform/task.ts`):
   - `id` (equal to the folder name), `title`, `category` (`reflex`, `planning`, `combined`);
   - `sentence`: what the agent is told;
   - `description`: shown to human players in the list; it must not give away rules the agent has to find out;
   - `keys`: key → meaning, as the prompt lists them;
   - `timeLimitS`;
   - `create(seed)`: returns a `TaskWorld`.
2. The `TaskWorld` holds a three.js `scene` and implements:
   - `step(input, tick)`: one tick; apply the input's turn, then move;
   - `camera()`: the first-person pose;
   - `outcome()`: `running`, `success` or `death` (a death restarts the task from its seed while the clock runs on);
   - `state()`: the ground truth for the log, never shown to the agent.
3. Take all randomness from `new Rng(seed)`, never from `Math.random()`, and keep `step`
   free of wall-clock time. Then the same seed with the same inputs gives the same episode.
   `Player` gives a ready first-person walker (w/a/s/d, 2 m/s).
4. Rebuild (`npm run build`). The task appears in the list and in agent mode, and
   `node scripts/replay.ts` can replay its logs.

`web/src/tasks/test_room/task.ts` is the smallest example.

## Tests

```bash
cd web && npm run typecheck && npm test          # action cases, executor, episodes, replay, E0 equivalence
cd python && uv run python -m unittest -v        # action cases, answer parser, gateway end to end
```

- `web/test/e0_equivalence.test.ts` replays the E0 recording through the new executor and test
  room. It checks that all 60 frames are at the recorded tick, position and view.
- `python/tests/test_gateway.py` runs the real gateway against the real platform code in Node
  (`web/scripts/headless_page.ts`, without WebGL: every frame is a 1×1 PNG). It also replays the saved log.
- The WebGL drawing and the human controls are only tested by hand in a browser.

## Open decisions

- **Clock for humans.** Human players see no clock by default, as agents do not. The list page has a switch for it, and every log records the setting.
- **Information for humans.** Human players get the same task sentence and keys as the agent, plus the task's `description` in the list.
- **Mouse turning.** Humans turn with the mouse (0.15° per pixel by default) or the arrow keys (120°/s). Agents turn in degrees. Both end up as per-tick turns in the log.
- **Rapier physics** (proposal, "Implementation") is not added yet. The test room needs none.
- **Cross-engine replay.** Replay is exact in the same JavaScript engine (Chrome and Node are both V8). Safari or Firefox may differ in the last digits of `Math.sin`/`cos`.
