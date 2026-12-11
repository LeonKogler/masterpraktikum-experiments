# RAPID-3D

**R**eflex **A**nd **P**lanning **I**n **D**ynamic worlds: a first-person 3D benchmark in the
browser in which the world never pauses. This folder holds the platform: the live clock, the
agent interface (a Python gateway), and a web app in which humans can play the same tasks for
the human baseline.

**Tasks.** The five reflex tasks exist (design and pilot numbers: `docs/reflex_tasks.md`); the
planning and combined tasks don't yet. The E0 test room (`test_room`) is listed under "Platform tests".

| Task | Hazard (section 1 → section 4 gets harder) | Jump needed |
|---|---|---|
| `r1_sliders` | blocks slide from wall to wall; 1 slow row → 2 faster rows | no |
| `r2_ferry` | a pit with a red bottom; a platform shuttles over it; its waits get shorter and its speed higher | no |
| `r3_barrels` | barrels roll out of the end wall behind the goal and down the whole corridor in 3 lanes, at random times and lanes; fastest near the goal | dodge or jump |
| `r4_gates` | red doors open a 1.2 m doorway every 2.5 s, for 1.6 s → 0.8 s | no |
| `r5_sweeper` | arms 0.4 m high turn around a post; 2 arms → 4 faster arms | yes |

All five share one course (`web/src/tasks/common/course.ts`) and one rule:
- **The task:** the sentence is *"Walk onto the green field without touching anything red."* The keys are w/a/s/d and `space` (jump: once per action or key press that holds it).
- **Layout:** safe zones alternate with the 4 hazard sections; the last zone is green.
- **A hit:** touching red puts the player back in the last zone reached. Movement is ignored and no hit counts for 0.5 s, the clock keeps running, and the milestones stay. The zones are safe, except in R3.
- **Milestones:** milestone k is reached when the player first enters zone k; milestone 4 is success.
- **Progress** = milestones reached / 4.
- **The seed** only changes the hazards' phases.

## Quick start

```bash
cd web && npm install && npm run build          # once, and after every change to web/src
cd ../python && uv sync                          # once
uv run python -m rapid3d.serve                   # http://127.0.0.1:8780/
```

- **Human play:** open http://127.0.0.1:8780/, enter a participant id, pick a task and a seed,
  press Play. Each finished episode is saved to `runs/human/<participant>/<task>/`.
- **Agents:** open http://127.0.0.1:8780/#/agent, pick an agent, a task, the number of runs N
  and the first seed, press Start. This tab runs the world, so keep it open and visible.
  Results are at http://127.0.0.1:8780/#/results and in `runs/agent/<time>_<agent>_<task>/`.
  Without the form: `uv run python -m rapid3d.run random_agent --task test_room --runs 5`
  (own gateway on :8781; open the URL it prints).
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
| `python/rapid3d/gateway.py` | the gateway: `Page` (the four methods), `run_episode`, the HTTP API of the web app |
| `python/rapid3d/agents/` | the agents, one file each, found automatically (`random_agent.py`, `sync_fast.py`, `sync_slow.py`, `async_fast.py`, `async_slow.py`) |
| `python/rapid3d/vlm/` | shared code of the VLM agents, not part of the benchmark: E0's models, OpenRouter client, prompts (`prompts/`), E0-style action lists (`actions.py`: check, answer parser, `run_actions`), the synchronous loop |
| `python/rapid3d/batch.py` | batches: one agent, one task, N runs; `batch.json` with results |
| `python/rapid3d/serve.py`, `run.py` | start the server for the web app; run a batch from the command line |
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

async with Gateway() as gw:                       # what the web app's Start button does,
    page = await gw.page()                        # once per run (batch.py)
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

**Adding an agent.** Put a file in `python/rapid3d/agents/`; its name is the agent's name.
It needs a one-line `DESCRIPTION` and `async def play(page, info)` (the `agent` above).
`info` also holds `run` and `runs` (the episode's number in the batch). The agent list is read
again for every batch, so new or changed agents need no server restart; a file that does not
load is listed with its error. `play` runs inside the server's event loop: use async clients
for model calls, or wrap blocking ones in `await asyncio.to_thread(...)`.

`random_agent.py` turns by a random angle (up to ±90°), then holds one or two random keys for
200 to 5000 ms, again and again. Its random numbers come from the episode's seed.

**Synchronous VLM agents** (`sync_fast.py`, `sync_slow.py`; loop in `vlm/sync_agent.py`). Each
turn: take a frame, send it with the frames of the last two turns to the model, wait for the
answer (nothing is pressed, the world keeps running), run the action list for at most the
action budget, release all keys, start the next turn. The prompt is E0's single-model prompt
(`vlm/prompts/system_sync.txt`) without the 4-action limit and with the budget instead.

| Agent | Model (E0 pick, via OpenRouter) | E0 p90, 3 frames | Action budget |
|---|---|---|---|
| `sync_fast` | Gemma 4 31B @ ModelRun, reasoning off | 0.76 s | 1000 ms |
| `sync_slow` | GPT-6 Luna (Medium) @ Google Vertex | 3.40 s | 4000 ms |

- The budget is the model's E0 p90 rounded up to whole seconds. With answers about as long as
  the budget, the agent thinks (idle) and acts about equally long. The asynchronous agents are
  to use the same budget per action chunk, so the two modes differ only in idle time.
- Longer lists are cut at the budget; the prompt then says "(cut off at 1000 ms)". An invalid
  answer or a failed call runs nothing; the next prompt says why.
- Thinking and action times in the prompt are game time from the platform's ticks.
- Every call is logged (`agent` events of type `model_call`): latency, tokens, cost, raw
  answer, prompt text without images; the first event (`agent_config`) holds model, provider,
  budget and the system prompt.
- They need `OPENROUTER_API_KEY` in the environment of the server process.

**Asynchronous VLM agents** (`async_fast.py`, `async_slow.py`; loop in `vlm/async_agent.py`).
Same models, budgets, history and answer format as the synchronous ones; the model thinks while
the actions run:

- The model is called without a break: right after an answer (once its actions have started)
  the agent takes the next frame and calls again.
- A valid answer's action list (a chunk, at most the budget) starts at once and replaces the
  running chunk, which is cut short there; the keys are not released in between. An invalid
  answer changes nothing. When a chunk ends before the next answer, nothing is pressed.
- With the newest image the model is told when its answer is expected (median of the last 5
  answers, at the start the E0 p90) and which actions will run until then, e.g.
  `[["w", 520], ["wait", 260]]` (computed by `actions_between` in `vlm/actions.py`).
- The prompt (`vlm/prompts/system_async.txt`) differs from the sync one only in how turns work.
- Each chunk is logged (`agent` event `chunk`), so the episode view draws thinking and acting
  in two lanes that overlap; a chunk's acting ends where the next one starts.

**Batches and results.** A batch plays one task N times with the seeds seed … seed+N−1.
`runs/agent/<time>_<agent>_<task>/batch.json` holds the settings, one entry per episode
(result, time, deaths, number of acts, frames, agent events and lag events) and a summary
(success rate, mean and median time to success, mean deaths); each episode has its own folder
with frames, `log.json` and `end.json`. Stopping a batch aborts the running episode. The
results view lists all batches and shows the episodes of each, with their logs. "details" opens
one episode (`#/results/<batch>/<run>`, `web/src/app/episode_view.ts`):

- a summary: result, share of time spent thinking and holding keys, calls, latency, cost;
- a timeline: model calls (thinking from the frame to the answer, then acting on it; invalid
  answers in red), held keys, turns, frames, lag; click a call to open its prompt;
- a slider with play button: the episode re-simulated from the log at that tick (`Replayer`
  in `replay.ts`), next to the last frame the agent had got and what it was doing;
- every model call with its prompt as sent, images included, and the answer.

**E0-style action lists** are an agent-side helper (`rapid3d/vlm/actions.py`), not part of the platform:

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
- hits (`hit`: hazard, section) and milestones (`milestone`: k), for tasks that have them;
- the press keys (jump) pressed in a tick, in the `input` event's `pressed`;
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
   - optional `milestones` (their number; the end then has `progress`) and `pressKeys` (keys that act once per press, e.g. `space` = jump);
   - `create(seed)`: returns a `TaskWorld`.
2. The `TaskWorld` holds a three.js `scene` and implements:
   - `step(input, tick)`: one tick; apply the input's turn, then move;
   - `camera()`: the first-person pose;
   - `outcome()`: `running`, `success` or `death` (a death restarts the task from its seed while the clock runs on);
   - `state()`: the ground truth for the log, never shown to the agent;
   - optional `events()`: hits and milestones since the last tick, which the episode counts and logs.
3. Take all randomness from `new Rng(seed)`, never from `Math.random()`, and keep `step`
   free of wall-clock time. Then the same seed with the same inputs gives the same episode.
   `Player` gives a ready first-person walker (w/a/s/d, 2 m/s; `stepVertical` adds jumping and falling).
   A course with a new kind of hazard section takes one `courseTask({...})` call (see the reflex tasks).
4. Rebuild (`npm run build`). The task appears in the list and in agent mode, and
   `node scripts/replay.ts` can replay its logs.

`web/src/tasks/test_room/task.ts` is the smallest example.

## Tests

```bash
cd web && npm run typecheck && npm test          # held input, episodes, replay, E0 equivalence, reflex tasks
cd python && uv run python -m unittest -v        # action lists, answer parser, agents, gateway and batches end to end
```

- `web/test/e0_equivalence.test.ts` replays the E0 recording (its action lists expanded to ticks
  by the same rules as `run_actions`) through the test room. It checks that all 60 frames are at the recorded tick, position and view.
- `python/tests/test_gateway.py` runs the real gateway against the real platform code in Node
  (`web/scripts/headless_page.ts`, without WebGL: every frame is a 1×1 PNG). It also replays the saved logs and runs batches of the random agent through the HTTP API.
- `web/test/reflex.test.ts` checks jumping, hits, respawn and milestones. It also checks solvability (R2):
  a scripted solver that reads the true state (`web/test/course_solver.ts`) solves every reflex task on
  seeds 1–5 without a hit, and the episodes replay exactly; an idle agent gets nothing; a random agent solves
  at most 2 of 40 seeds (6 of 40 on R1, the known weak spot: `docs/reflex_tasks.md`).
- The WebGL drawing, the human controls and the web app's views are only tested by hand in a browser.

## Open decisions

- **Clock for humans.** Human players see no clock by default, as agents do not. The list page has a switch for it, and every log records the setting.
- **Information for humans.** Human players get the same task sentence and keys as the agent, plus the task's `description` in the list.
- **Mouse turning.** Humans turn with the mouse (0.15° per pixel by default) or the arrow keys (120°/s). Agents turn in degrees. Both end up as per-tick turns in the log.
- **Turn speed.** An agent's turn is applied in one tick, whatever its size. A limit (e.g. 360°/s) may be needed for reflex tasks.
- **Rapier physics** (proposal, "Implementation") is not added yet. The test room needs none.
- **Cross-engine replay.** Replay is exact in the same JavaScript engine (Chrome and Node are both V8). Safari or Firefox may differ in the last digits of `Math.sin`/`cos`.
