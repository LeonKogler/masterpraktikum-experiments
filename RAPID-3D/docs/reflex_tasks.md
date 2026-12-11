# Reflex tasks and milestones

Five reflex tasks, ordered from slow to fast hazards. They are implemented in
`web/src/tasks/common/course.ts` and `web/src/tasks/r1_sliders` … `r5_sweeper`; the tests and a
scripted solver are in `web/test/reflex.test.ts` and `web/test/course_solver.ts`.

- **Modules for the combined tasks:** each hazard is a module that can later be placed into the planning worlds.
- **Difficulty:** within a task, every section is a little harder than the one before.
- **Status:** the numbers are pilot values (section 6). Nobody has played the tasks yet: the human-player check is still open.

## 1. Shared rules

**Course.** A straight corridor, 4 m wide, walls 3 m high. Safe zones and hazard sections alternate:

```
start zone 0 | section 1 | zone 1 | section 2 | zone 2 | section 3 | zone 3 | section 4 | zone 4 (green, goal)
   2 m           L m        2 m       L m        2 m       L m        2 m       L m          2 m
```

- **Difficulty ramp:** section 1 is the easiest and each section is a little harder than the one before (table in section 3).
- **Safe zones:** hazards never enter a zone, so a respawn is safe. The exception is R3, whose barrels roll down the whole corridor; there only zone 0 is safe.
- **Colours:** zone floors are light grey and section floors white; zone 4 is entirely green. All hazards are red, and red is used for nothing else.

**Task sentence** (the same for all five): *"Walk onto the green field without touching anything red."*
The agent is told the rule. A reflex task asks for timing only, with nothing to discover (R1).

**Controls** (the same for all five, and the same in the combined tasks): `w a s d`, turning, and
`space` to jump. Jumping is useless in some tasks; it is still listed so that the controls give no
hints.

**Player.**
- Radius 0.3 m, eye height 1.6 m, walking speed 2 m/s.
- Starts in zone 0, facing the goal, with the **view pitched 15° down**. With this pitch the floor is visible from 1.6 m ahead, instead of 2.8 m at 0°.
- The start pose is fixed, not taken from the seed.

**Jump.**
- A jump starts when an action containing `space` begins while the player stands on something; for a human, when the key goes down. Holding the key does not jump again. So `["w+space", 900]` is one jump, and two such actions in a row are two jumps.
- A press in the air is kept for 9 ticks (0.15 s) and jumps on landing.
- Physics: 4.5 m/s upwards and gravity 9.81 m/s², stepped once per tick. That gives a peak of 1.0 m and 0.92 s (55 ticks) in the air.
- The time spent above a height h is about 0.92 s × √(1 − h/1.0 m), for example 0.65 s above 0.5 m.
- Moving works in the air as on the ground, so a running jump covers about 1.8 m.
- The player stands while the point under its centre is on solid ground. Moving platforms carry it.

**Hit.**
- **What counts:** the player's cylinder (radius 0.3 m, 1.8 m tall, from the feet) overlaps a red volume, or the feet touch red floor.
- **What happens:**
  - `hits += 1`, and the log gets `hit {hazard, section or zone}`;
  - the player goes to the middle of the **last zone reached**, facing the goal, pitch −15°;
  - for 0.5 s, movement input is ignored and no hit counts. Without this, a held `w` would walk straight back into the hazard before the agent has seen the respawn;
  - in R3 the player comes back in the lane that stays free longest.
- **What stays:** the clock keeps running, and milestones already reached stay reached.

**Time limit:** 120 s for all five tasks.

## 2. Milestones and scores

| Milestone | Reached when | Log |
|---|---|---|
| M1–M3 | the player's whole body is inside zone 1, 2, 3 for the first time (centre ≥ 0.3 m past the zone's start line) | `milestone {k}` |
| M4 | the player stands in zone 4 (the green goal) = **success** | `milestone {k: 4}`, and the episode ends |

**Per episode** (in `end.json` and in the batch summary):
- success;
- **progress** = milestones reached / 4 (1.0 ⇔ success);
- time to success;
- hits.

The log also gives, for each section, the hits in it and the time from one milestone to the next.

Milestones are not shown to the agent.

## 3. The five tasks

Two numbers describe each task:
- **slack:** how much the start of the critical move may be off and still pass;
- **warning:** how long the critical moment can be seen coming.

E0 p90 latencies for comparison: fast model 0.76 s, slow model 3.40 s. When the slack is shorter than an
agent's latency, reacting is too late. The agent then has to predict the periodic motion and send a timed
action list such as `[["wait", 300], ["w", 1000]]`.

Difficulty per section:

| Task (L) | Section 1 | Section 2 | Section 3 | Section 4 |
|---|---|---|---|---|
| R1 Sliders (5 m) | 1 row, 0.35 m/s | 1 row, 0.5 m/s | 2 rows, 0.5 m/s | 2 rows, 0.65 m/s |
| R2 Ferry (4 m) | waits 3.0 s, 0.4 m/s | 2.5 s, 0.5 m/s | 2.0 s, 0.6 m/s | 1.5 s, 0.7 m/s |
| R3 Barrels (6 m) | barrels at ~1.5–1.9 m/s | ~2.1–2.5 m/s | ~2.7–3.1 m/s | ~3.3–3.7 m/s |
| R4 Gates (3 m) | open 1.6 s of 2.5 s | 1.3 s | 1.0 s | 0.8 s |
| R5 Sweeper (5 m) | 2 arms, turn 5 s | 3 arms, 5 s | 4 arms, 5 s | 4 arms, 4 s |

### R1 Sliders: slow, a sanity check
- **Hazard:** red blocks slide from wall to wall and back at constant speed.
  - Each block is 1.2 m across, 0.8 m along the course and 1.2 m high, too tall to jump over.
  - Sections 1–2 have one row in the middle. Sections 3–4 have two rows, 1.4 m and 3.6 m into the section, with 1.4 m between them to stop.
- **Solution:** stand at one side, wait until the block moves away, and walk past. In sections 3–4 you can do it one row at a time.
- **Slack:** several seconds.
- **Seed:** each block's start position and direction.
- **Expected:** every agent passes, in sync mode too. If not, the problem is basic control, not speed.
- **Known weakness:** a random agent solves R1 in about 6–12% of episodes (section 6).

### R2 Ferry: moving platform over a pit
- **Hazard:** each section is a pit 0.5 m deep with a red bottom. Falling in is a hit.
- **The platform:** 2.0 m long, as wide as the corridor, its top level with the floor.
  - It shuttles between the edges of the pit, travelling 2 m and waiting at each edge.
  - It carries the player.
- **Solution:**
  - step on while it waits at the near edge;
  - **stop** (holding `w` walks off the front into the pit);
  - ride;
  - step off while it waits at the far edge.
- **Slack:** the wait at the edge, 3.0 s down to 1.5 s. A jump extends it, because gaps up to about 1.4 m can be jumped.
- **Seed:** each platform's phase.
- **What it tests:** waiting and stopping in time.

### R3 Barrels: seen from far away, dodge or jump
- **Hazard:** red barrels (1.1 m long, 0.5 m across, lying across a lane) roll toward the player in 3 lanes.
  - They come out of openings in the end wall, behind the green field, and roll down the whole corridor. The whole run can be seen ahead.
  - They drop into slots 0.6 m into section 1, so zone 0 stays safe.
  - **Random schedule:** the time to the next barrel is random, 0.4–1.6 s (1.0 s on average), and so is its lane, with at least 1.5 s between two barrels in the same lane. There is no pattern to learn; the agent has to watch the corridor, which shows everything about 10 s ahead.
- **Difficulty ramp:** the barrels slow down as they roll. Their speed falls linearly with the distance from the start, from 4.0 m/s at the end wall to 1.5 m/s at the slots.
- **Solution:**
  - change lane, which takes 0.67 s;
  - or jump over a barrel. That only works while walking toward it: a slow barrel takes longer to pass than the jump lasts.
- **Seed:** the whole schedule (times and lanes).
- **Zones:** except zone 0, the zones are not safe in R3. After a hit the player comes back in the zone's safest lane, with the 0.5 s without hits.

### R4 Gates: a short opening
- **Hazard:** in the middle of each section, two red sliding doors close the corridor.
  - Every 2.5 s they open a 1.2 m doorway, taking 0.1 s to open and 0.1 s to close.
  - They stay open 1.6 s at the first gate, down to 0.8 s at the last.
  - Touching a door is a hit, and so is being caught by it.
- **Solution:**
  - stand in front of the door;
  - start walking right after it opens (getting through takes about 0.5 s).
  - The slack is the open time minus 0.5 s: about 1.1 s, falling to 0.3 s.
  - The moment it opens can only be predicted from the period.
- **Seed:** each gate's phase.
- **What it tests:** timing an action list ahead from an observed period.

### R5 Sweeper: jumping in rhythm, the fastest
- **Hazard:** a red post (radius 0.15 m, 1 m tall) in the middle of each section carries red arms.
  - The arms are 2.3 m long and 0.4 m above the floor, with a 0.15 m cross-section. The side walls have slots for them.
  - A point is swept every 2.5 s in section 1, then every 1.67 s, every 1.25 s, and every 1.0 s in section 4.
- **Solution:**
  - jump over the arms: the player is above them for about 0.65 s;
  - in section 1, slipping through between two arms may also work;
  - in section 4, two jumps in a row: `["w+space", 900], ["w+space", 900]`.
- **Seed:** each start angle. The **direction of rotation is fixed**, because with few arms one direction can be slipped through and the other can't.

## 4. Use in the combined tasks

Each hazard is a module with its own settings:
- R1: rows, speed;
- R2: waits, speed;
- R3: lanes, speed profile, gaps;
- R4: open time;
- R5: arms, turn time.

A combined task places modules on the route of a planning world: barrels in corridors, gates in
doorways, a ferry over a gap, a sweeper in a room. It uses the same settings as one level of the matching reflex task.

- **Milestones:** the combined task uses its planning task's milestones and also logs the hits per module.
- **Respawn:** at the last safe spot before the module, with the planning progress kept.

## 5. What the seed changes

**Changes:** only the phases: R1 block positions and directions, R2 platform phases, R3 barrel schedule, R4
door phases, R5 start angles.

**Fixed per task:** layout, sizes, speeds, periods, open times, arm counts, rotation direction, start pose,
time limit.

R1, R2, R4 and R5 are periodic, so the phase only changes *when* the agent meets them, not how hard they are. R3 is random, so a seed can be a little easier or harder than another; average over seeds.

## 6. Pilot numbers

| Task | Scripted solver, seeds 1–30 | min / median / max time | Jumps per episode | Random agent wins, seeds 1–100 | Random: mean progress | Random: hits per episode |
|---|---|---|---|---|---|---|
| R1 Sliders | 30/30 | 14.3 / 16.3 / 21.9 s | 0 | 6/100 | 0.51 | 9.4 |
| R2 Ferry | 30/30 | 30.4 / 44.6 / 58.8 s | 0 | 0/100 | 0.01 | 18.6 |
| R3 Barrels | 30/30 | 15.7 / 15.7 / 16.4 s | 5.3 | 0/100 | 0.07 | 19.5 |
| R4 Gates | 30/30 | 9.7 / 11.6 / 14.4 s | 0 | 1/100 | 0.21 | 16.7 |
| R5 Sweeper | 30/30 | 14.1 / 14.8 / 15.6 s | 2.2 | 0/100 | 0.25 | 19.3 |

- **Scripted solver:** reads the true state and solves every seed without a hit.
- **Random agent:** presses 1–2 random keys including space, with a random turn, each held 0.2–5 s.
- **The test** (`reflex.test.ts`) allows the random agent at most 6 of 40 wins on R1 and at most 2 of 40 on the others.

## 7. History and open points

**History:**
- **First design:** R1 had one 1 m block per section.
  - The random agent solved it in about half of the episodes. It keeps its progress after a hit, so random wandering ratchets forward.
  - Two rows of 2 m blocks with no room to stop brought that to 0, but made R1 too hard.
- **R3 schedule:** first a repeating lane sequence of 6, one barrel per second; now random times and lanes, so it can't be predicted from a pattern.
- **Current R1:** smaller blocks, room to stop, and the per-section ramp. The random agent wins 6–12%.
- **The trade-off:** a 60 s time limit would cut the random wins to about 2%, but would also squeeze slow agents.

**Open:**
- **R1 and the random agent:** requirement R2 says a random agent can't solve a task; the current R1 breaks this in about 6–12% of episodes. Possible fixes:
  - accept it and report it;
  - a shorter time limit for R1;
  - harder last sections.
- **Human player check:** especially R5 section 4 and R4 section 4 (0.3 s slack).
- **R2 time limit:** the solver needs up to 59 s, so 120 s may be tight for agents that need retries.
- **No shadows:** the −15° start pitch and the dark edge lines are the only depth cues.
