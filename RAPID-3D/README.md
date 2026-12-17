# RAPID-3D

**R**eflex **A**nd **P**lanning **I**n **D**ynamic worlds: a first-person 3D benchmark in the
browser in which the world never pauses. This folder holds the platform: the live clock, the
agent interface (a Python gateway), and a web app in which humans can play the same tasks for
the human baseline.

**Tasks.** The five reflex tasks (design and pilot numbers: `docs/reflex_tasks.md`) and the five
planning tasks (`docs/planning_tasks.md`) exist; the combined tasks don't yet. The E0 test room
(`test_room`) is listed under "Platform tests".

### Reflex tasks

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

### Planning tasks

| Task | What the agent has to find out (milestones 1-4) |
|---|---|
| `p1_doors` | which token opens which of 4 doors; the key to door 4 lies back in room 3 (doors 1, 2, 3; green field behind door 4) |
| `p2_workshop` | what each of 5 machines does, to make the object floating above the green pad: its colour, its shape, a ball on top, a base (objects with 1, 2, 3 of these; ordered object delivered) |
| `p3_bridges` | which plates raise which bridge tiles; 4 gaps with islands between them, gap k has k tiles and k plates before it, and only one set of those plates closes it (standing on island 1, 2, 3; green field past gap 4) |
| `p4_blocks` | that blocks can be pushed and that blocks on all plates open a room's door; 3 rooms (doors 1, 2; a plate in room 3; green field behind door 3) |
| `p5_portals` | where the portals of 6 look-alike rooms lead; the green room is 4 portals away (rooms 3, 2, 1 portals from it; green field) |

All five share `web/src/tasks/common/rooms.ts` and these rules:
- **The task:** the sentence is *"Walk onto the green field."*, except in P2. The keys are the same as in the reflex tasks; jumping is never needed.
- **Touching, no interact key:** things react when the player walks into them or onto them, once per touch.
- **Carrying:** at most one object, shown in the lower right of the view.
- **No dead ends:** every wrong try can be undone (swap, fresh object, plate again, reset tile).
- **Nothing is red** (red stays for hazards, for the combined tasks); green is the goal.
- **Milestones:** 4, each a step that takes finding something out; the 4th is success, the green field right behind the last step. **Time limit:** 180 s.
- **The seed** decides what each thing does and where things stand; every layout is solvable.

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
  Results are at http://127.0.0.1:8780/#/results and in `runs/agent/<time>_<agent>_<options>_<task>/`.
  Without the form: `uv run python -m rapid3d.run fast_agent --task r3_barrels --runs 10
  --param mode=sync --param frames=4 --param spacing_s=0.5` (own gateway on :8781; open the URL
  it prints).
- **Development:** `npm run dev` in `web/` serves the app with live reload on :5173 and
  forwards `/api` and `/ws` to a gateway on :8780.

## Layout

| Path | What it is |
|---|---|
| `web/src/platform/` | the platform, in TypeScript: `constants.ts` (60 Hz, 768×432), `input.ts` (per-tick input, the agent's held keys), `episode.ts`, `clock.ts` (live clock), `log.ts`, `replay.ts`, `renderer.ts`, `session.ts` (agent protocol, page side), `task.ts` (task interface), `player.ts` (first-person walker), `rng.ts` (seeded random numbers) |
| `web/src/tasks/<id>/task.ts` | one task per folder; found automatically |
| `web/src/tasks/common/` | shared parts of the tasks: the reflex course (`course.ts`), the rooms of the planning tasks (`rooms.ts`) |
| `web/src/app/` | the web app: task list, human play, agent mode |
| `web/test/` | Node tests (`npm test`) |
| `web/scripts/replay.ts` | replays a logged episode and checks that it ends in the same state |
| `python/rapid3d/gateway.py` | the gateway: `Page` (the four methods), `run_episode`, the HTTP API of the web app |
| `python/rapid3d/agents/` | the agents, one file each, found automatically (`random_agent.py`, `fast_agent.py`, `slow_agent.py`) |
| `python/rapid3d/vlm/` | shared code of the VLM agents, not part of the benchmark: E0's models, OpenRouter client, prompts (`prompts/`), E0-style action lists (`actions.py`: check, answer parser, `run_actions`), the synchronous loop |
| `python/rapid3d/batch.py` | batches: one agent (with its options), one task, N runs; `batch.json` with results |
| `python/rapid3d/stats.py` | the statistics of a batch (per episode from the log, then over the batch) |
| `python/rapid3d/sweep.py` | sweeps: every combination of an agent's options on several tasks, one batch each, one after the other |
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
`info` also holds `run` and `runs` (the episode's number in the batch) and `params`. An agent
can declare options as `PARAMS = [{"name", "label", "choices", "default"}, ...]`: the web app
shows a select for each, the batch stores the chosen values (also in its folder name), and
`play` finds them in `info["params"]` (on the command line: `--param name=value`). The agent list is read
again for every batch, so new or changed agents need no server restart; a file that does not
load is listed with its error. `play` runs inside the server's event loop: use async clients
for model calls, or wrap blocking ones in `await asyncio.to_thread(...)`.

`random_agent.py` turns by a random angle (up to ±90°), then holds one or two random keys for
200 to 5000 ms, again and again. Its random numbers come from the episode's seed.

**VLM agents** (`fast_agent.py`, `slow_agent.py`; options in `vlm/ablation.py`, loops in
`vlm/sync_agent.py` and `vlm/async_agent.py`, images in `vlm/frames.py`). The two agents differ
only in the model; three options are chosen per batch in the web app (or with `--param`):

| Option | Choices | Default |
|---|---|---|
| `mode` | `sync`, `async` | `sync` |
| `frames` (images per call, at most) | 1, 2, 3, 4, 6, 8, 10 | 3 |
| `spacing_s` (time between images) | `turns`, 0.25, 0.5, 1, 2, 4 | `turns` |

| Agent | Model (E0 pick, via OpenRouter) | E0 p90, 3 frames | Action budget |
|---|---|---|---|
| `fast_agent` | Gemma 4 31B @ ModelRun, reasoning off | 0.76 s | 1000 ms |
| `slow_agent` | GPT-6 Luna (Medium) @ Google Vertex | 3.40 s | 4000 ms |

- **Images.** A call gets up to N images, the newest last, each labelled with its age; a list
  in the prompt says what happened in the last two turns. With `spacing_s=turns` the images are
  those taken at the start of the last N−1 model calls plus the newest, as in the first agents
  (frames 3 + turns gives exactly their images); the gaps then depend on how long the model
  thinks. With a number S the images are S seconds apart; past frames cannot
  be rendered afterwards, so a buffer takes frames in the background every S/3 (at most every
  0.5 s); image k is the buffered frame closest to newest − k·S, so the real gaps can differ
  from S by up to about S/3 (the prompt gives every image's real age). Near the start of an
  episode there are fewer images. Background frames are logged (`frame` with `sample: true`)
  but only saved if sent to the model.
- **Sync** (`mode=sync`). Each turn: take a frame, send it with the earlier images to the
  model, wait for the answer (nothing is pressed, the world keeps running), run the action
  list for at most the action budget, release all keys, start the next turn. The prompt is
  E0's single-model prompt (`vlm/prompts/system_sync.txt`) without the 4-action limit and with
  the budget instead.
- **Async** (`mode=async`). The model thinks while the actions run: it is called again right
  after each answer (once its actions have started). A valid answer's action list (a chunk, at
  most the budget) starts at once and replaces the running chunk, which is cut short there;
  the keys are not released in between. An invalid answer changes nothing. When a chunk ends
  before the next answer, nothing is pressed. With the newest image the model is told when its
  answer is expected (median of the last 5 answers, at the start the E0 p90) and which actions
  will run until then, e.g. `[["w", 520], ["wait", 260]]` (`actions_between` in
  `vlm/actions.py`). The prompt (`vlm/prompts/system_async.txt`) differs from the sync one only
  in how turns work. Each chunk is logged (`agent` event `chunk`), so the episode view draws
  thinking and acting in two lanes that overlap.
- **Budget.** The model's E0 p90 (3 frames) rounded up to whole seconds, the same in both
  modes, so they differ only in idle time. Longer lists are cut at the budget; the prompt then
  says "(cut off at 1000 ms)". More images make calls slower; the budget stays the same.
- An invalid answer or a failed call runs nothing; the next prompt says why. Thinking and
  action times in the prompt are game time from the platform's ticks.
- Every call is logged (`agent` events of type `model_call`): latency, tokens, cost, raw
  answer, prompt text without images, the ids of the images; the first event
  (`agent_config`) holds mode, images, model, provider, budget and the system prompt.
- They need `OPENROUTER_API_KEY` in the environment of the server process.

**Batches and results.** A batch plays one task N times with the seeds seed … seed+N−1.
`runs/agent/<time>_<agent>[_<options>]_<task>/batch.json` holds the settings (with the agent's
options), one entry per episode (result, time, progress, hits, milestone times, model calls,
latencies, tokens, cost, share of time holding keys, acts, frames, lag events) and a summary
(`python/rapid3d/stats.py`); each episode has its own folder with frames, `log.json` and
`end.json`. The batch view shows the statistics over all finished episodes:

- success rate with a Wilson 95% interval;
- for progress, time to success, episode time, hits, time holding keys, calls, images and
  cost per episode: n, mean, SD, 95% bootstrap interval of the mean, median, min, max;
- per milestone: in how many episodes it was reached and how long it took; how many episodes
  ended with 0, 1, … milestones;
- model calls: invalid and failed answers, latency (mean, median, p90, max), tokens per call,
  total cost;
- a CSV of the episodes for your own analysis.

Batches from before the statistics get them computed from their logs the first time they are
opened. Stopping a batch aborts the running episode. The
results view lists all batches and shows the episodes of each, with their logs. "details" opens
one episode (`#/results/<batch>/<run>`, `web/src/app/episode_view.ts`):

- a summary: result, share of time spent thinking and holding keys, calls, latency, cost;
- a timeline: model calls (thinking from the frame to the answer, then acting on it; invalid
  answers in red), held keys, turns, frames, lag; click a call to open its prompt;
- a slider with play button: the episode re-simulated from the log at that tick (`Replayer`
  in `replay.ts`), next to the last frame the agent had got and what it was doing;
- every model call with its prompt as sent, images included, and the answer.

**Sweeps.** A sweep runs every combination of chosen option values of one agent on several
tasks, N runs each with the same seeds, as ordinary batches one after the other on one page
(`python/rapid3d/sweep.py`). Combinations that are the same setting are run once: an agent
can define `CANONICAL(params)` (fast_agent and slow_agent: with 1 image the spacing does
not matter, so it is set to "turns"). The order keeps the tasks of a setting together, so a
stopped sweep leaves whole settings. Start one in agent mode ("Sweep" below the batch form:
tick the values and tasks; it shows how many settings, episodes and hours at most), or from
the command line, which starts its own gateway on port 8781 (`--port`) and prints the
agent-mode URL to open in a browser tab (keep it visible):

```bash
cd python
uv run python -m rapid3d.sweep fast_agent --tasks r3_barrels,r4_gates \
  --grid frames=1,2,4,8 --grid spacing_s=turns,0.25,1,4 --runs 10 --seed 101 --dry-run
```

`--dry-run` prints the plan (here 13 settings × 2 tasks × 10 runs = 260 episodes, at most
8.7 h). `runs/sweeps/<time>_<agent>/sweep.json` holds the grid, tasks, runs, seed, status and
one item per batch (options, task, batch id, status); each batch's `batch.json` names its
sweep. A failed or stopped batch stops the sweep. `#/sweeps/<id>` shows its progress and
the comparison of its batches.

**Comparison** (`web/src/app/compare_data.ts`, `compare.ts`): the batches of a sweep, or
batches ticked in the results view ("Compare selected", `#/compare/<id>,<id>,…`), side by
side:

- by setting (agent + options), best first: the mean score per task, where the score of an
  episode is its progress (or 0/1 for success in a task without milestones); the mean over
  the tasks, each task weighing the same; "vs best": the mean paired difference to the best
  setting on the same task and seed, in percentage points, with a 95% bootstrap interval
  (an interval that holds 0 means the two are not told apart by these runs); hits, median
  latency, images per call and cost per episode;
- by batch: success rate (Wilson interval), progress (bootstrap interval), hits, time to
  success, calls, images, latency (median, p90), cost;
- a CSV with one row per batch (options as columns) for your own analysis.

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
   A course with a new kind of hazard section takes one `courseTask({...})` call (see the reflex tasks);
   a planning task extends `RoomWorld` and is made with `planningTask({...})` (`common/rooms.ts`).
4. Rebuild (`npm run build`). The task appears in the list and in agent mode, and
   `node scripts/replay.ts` can replay its logs.

`web/src/tasks/test_room/task.ts` is the smallest example.

## Tests

```bash
cd web && npm run typecheck && npm test          # held input, episodes, replay, E0 equivalence, reflex and planning tasks
cd python && uv run python -m unittest -v        # action lists, answer parser, agents, gateway and batches end to end
```

- `web/test/e0_equivalence.test.ts` replays the E0 recording (its action lists expanded to ticks
  by the same rules as `run_actions`) through the test room. It checks that all 60 frames are at the recorded tick, position and view.
- `python/tests/test_gateway.py` runs the real gateway against the real platform code in Node
  (`web/scripts/headless_page.ts`, without WebGL: every frame is a 1×1 PNG). It also replays the saved logs and runs batches of the random agent through the HTTP API.
- `python/tests/test_frames.py` checks the spaced images (which frames are picked, fewer at the
  start), the agents with options and the statistics (Wilson interval, bootstrap, milestones).
- `web/test/reflex.test.ts` checks jumping, hits, respawn and milestones. It also checks solvability (R2):
  a scripted solver that reads the true state (`web/test/course_solver.ts`) solves every reflex task on
  seeds 1–5 without a hit, and the episodes replay exactly; an idle agent gets nothing; a random agent solves
  at most 2 of 40 seeds (6 of 40 on R1, the known weak spot: `docs/reflex_tasks.md`).
- `web/test/planning.test.ts` checks the rules of each planning task (swapping tokens, doors,
  machines, plates, falling, pushing, the reset tile, portals) and that every seed gives a
  solvable layout. A scripted solver (`web/test/plan_solver.ts`) solves each task on seeds 1–8 in
  under half the time limit, and the episodes replay exactly. An idle agent gets nothing; a random
  agent solves at most 2 of 40 seeds (rates over 200 seeds: `docs/planning_tasks.md`).
- The WebGL drawing, the human controls and the web app's views are only tested by hand in a browser.

## Open decisions

- **Clock for humans.** Human players see no clock by default, as agents do not. The list page has a switch for it, and every log records the setting.
- **Information for humans.** Human players get the same task sentence and keys as the agent, plus the task's `description` in the list.
- **Mouse turning.** Humans turn with the mouse (0.15° per pixel by default) or the arrow keys (120°/s). Agents turn in degrees. Both end up as per-tick turns in the log.
- **Turn speed.** An agent's turn is applied in one tick, whatever its size. A limit (e.g. 360°/s) may be needed for reflex tasks.
- **Rapier physics** (proposal, "Implementation") is not added yet. The test room needs none.
- **Cross-engine replay.** Replay is exact in the same JavaScript engine (Chrome and Node are both V8). Safari or Firefox may differ in the last digits of `Math.sin`/`cos`.
