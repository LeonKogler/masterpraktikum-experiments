# RAPID-3D

**R**eflex **A**nd **P**lanning **I**n **D**ynamic worlds: a first-person 3D benchmark in the
browser in which the world never pauses. This folder holds the platform: the live clock, the
agent interface (a Python gateway), and a web app in which humans can play the same tasks for
the human baseline.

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
  mode, then idles until the time limit (30 s). Logs and frames go to `runs/agent/<time>_<task>_seed<k>/`.
- **Development:** `npm run dev` in `web/` serves the app with live reload on :5173 and
  forwards `/api` and `/ws` to a gateway on :8780.

## Layout

| Path | What it is |
|---|---|
| `web/src/platform/` | the platform, in TypeScript: `constants.ts` (60 Hz, 768×432), `input.ts` (per-tick input, the agent's held keys), `episode.ts`, `clock.ts` (live clock), `log.ts`, `replay.ts`, `renderer.ts`, `session.ts` (agent protocol, page side), `task.ts` (task interface), `player.ts` (first-person walker), `rng.ts` (seeded random numbers) |
| `web/src/tasks/<id>/task.ts` | one task per folder; found automatically |
| `web/src/app/` | the web app: task list, human play, agent mode |
| `web/test/` | Node tests (`npm test`) |
| `web/scripts/replay.ts` | replays a logged episode and checks that it ends in the same state |
| `python/rapid3d/gateway.py` | the gateway that agents use: `Page` (the four methods) and `run_episode` |
| `python/rapid3d/actions.py` | agent-side helpers for E0-style action lists: check, model-answer parser, `run_actions` |
| `python/rapid3d/demo_agent.py` | scripted agent that uses every part of the interface |
| `runs/` | output (not versioned) |

## How the platform works

**Live clock (R3).** The browser runs the world at a fixed 60 ticks per second of wall time.
It never waits for an agent or a player. If the browser falls behind (busy or hidden tab),
it simulates the missed ticks at once and logs a `lag` event. A world-speed multiplier
exists (`reset(..., speed=2)`); the experiments use 1.

**Agent interface (R4, R6).** The page connects to the gateway over a WebSocket. An agent is
an async function `agent(page, info)` with four methods on `page`:

| Call | What it does |
|---|---|
| `await page.reset(task, seed)` | starts an episode at once (a running one is aborted); returns the task sentence, keys, frame size, time limit and speed. `run_episode` calls it for you. |
| `await page.observe()` | a frame taken now: `frame_id`, `tick`, `time_ms`, PNG bytes |
| `await page.act(keys, yaw=0, pitch=0)` | holds exactly these keys from the next tick on, until the next `act` (`[]` releases all), and turns the view once by yaw/pitch degrees (negative yaw = left, positive pitch = up; pitch stops at ±90). Returns the tick it applies at. |
| `await page.log(event)` | adds e.g. a model call to the episode's log; returns the tick |

```python
async def agent(page, info):
    while True:                                   # no code for the end needed
        frame = await page.observe()
        keys, yaw = my_policy(frame.png)          # e.g. a model call; the world keeps running
        await page.act(keys, yaw=yaw)

async with Gateway() as gw:
    page = await gw.page()                        # waits for the browser tab at #/agent
    end = await run_episode(page, agent, "test_room", seed=1)
```

- **The end is automatic.** `run_episode` cancels the agent when the episode ends (success or
  time limit), also in the middle of a model call. An agent call that meets an ended episode
  raises `EpisodeEnded`, which `run_episode` also takes as a normal end. If the agent returns
  early, its keys are released and the episode runs on to its time limit. If the agent raises,
  the episode is aborted, its log is saved and the error is raised.
- Calls can be in flight at the same time, so an agent can act while a model call is pending.
- The agent never gets the world state: only frames, and the task info from `reset`. Frames
  carry ticks; turning them into ages in ms for the prompt is the agent's job.
- What an agent does between calls is up to it: how often it looks, how far it plans, how long
  a press lasts. The platform sets no limit on any of that.

**E0-style action lists** are an agent-side helper (`rapid3d/actions.py`), not part of the platform:

```json
[["turn", -30, 0], ["w", 400], ["w+d", 200], ["wait", 300]]
```

- `check_actions` checks a list with E0's rules, without a length limit; `parse_answer` checks a model's answer text.
- `await run_actions(page, actions, speed)` plays a list through `page.act`. Turns at the head
  go with the next key press; durations round to ticks, at least one (400 ms = 24 ticks);
  nothing is held afterwards. To replace a running list, cancel its task and start the new one.
- Timing comes from the agent process's clock, so a press can start or end up to about one
  tick (17 ms) late. The log records the tick at which every `act` applied, so replay stays exact.

**Log (R7).** There is one tick-stamped log per episode (`log.ts` lists the event types):

- every input that took effect;
- every `act`, with the tick it arrived in and the tick it applied at;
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
cd web && npm run typecheck && npm test          # held input, episodes, replay, E0 equivalence
cd python && uv run python -m unittest -v        # action lists, answer parser, gateway end to end
```

- `web/test/e0_equivalence.test.ts` replays the E0 recording (its action lists expanded to ticks
  by the same rules as `run_actions`) through the test room. It checks that all 60 frames are at the recorded tick, position and view.
- `python/tests/test_gateway.py` runs the real gateway against the real platform code in Node
  (`web/scripts/headless_page.ts`, without WebGL: every frame is a 1×1 PNG). It also replays the saved log.
- The WebGL drawing and the human controls are only tested by hand in a browser.

## Open decisions

- **Clock for humans.** Human players see no clock by default, as agents do not. The list page has a switch for it, and every log records the setting.
- **Information for humans.** Human players get the same task sentence and keys as the agent, plus the task's `description` in the list.
- **Mouse turning.** Humans turn with the mouse (0.15° per pixel by default) or the arrow keys (120°/s). Agents turn in degrees. Both end up as per-tick turns in the log.
- **Turn speed.** An agent's turn is applied in one tick, whatever its size. A limit (e.g. 360°/s) may be needed for reflex tasks.
- **Rapier physics** (proposal, "Implementation") is not added yet. The test room needs none.
- **Cross-engine replay.** Replay is exact in the same JavaScript engine (Chrome and Node are both V8). Safari or Firefox may differ in the last digits of `Math.sin`/`cos`.
