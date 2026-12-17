# Planning tasks

Five planning tasks. In each, the agent has to find out by trying how the world works, then
do several steps that depend on each other. They are implemented in
`web/src/tasks/common/rooms.ts` (shared parts) and `web/src/tasks/p1_doors` … `p5_portals`.
The tests and a scripted solver are in `web/test/planning.test.ts` and `web/test/plan_solver.ts`.

- **Combined tasks later:** each world is meant to become a combined task by adding motion
  (doors that lock again, red hazards from the reflex tasks). That is not built yet.
- **Status:** nobody has played these tasks yet. The time limit and the difficulty are first
  guesses.

## 1. Shared rules

**Controls:** the same as the reflex tasks: `w a s d`, turning, and `space` to jump. Jumping is
never needed; it is listed so that the controls are the same everywhere and give no hints.

**Touching instead of an interact key.** The player uses things by walking into them (stands,
doors, machines, blocks) or onto them (plates, tiles, pads).
- An object reacts once, when a touch starts (the player comes within 6 cm of its side). To use
  it again, step away and walk into it again.
- Plates and tiles react when the player's centre comes onto them.

**Carrying.** The player carries at most one object. It is drawn in the lower right of the view,
0.5 m in front of the eye and over everything else, so the agent can see what it holds (the
agent sees only frames).

**Colours.** Nothing in a planning task is red; red stays reserved for hazards, so the reflex
hazards can be added for the combined tasks. Green is the goal. Doors are grey and have no
markings.

**No dead ends.** A wrong try only costs time:
- P1: tokens can always be swapped back;
- P2: a stand swaps any object for a fresh one;
- P3: plates can be stepped on again;
- P4: a reset tile puts the room's blocks back where they started.

**Player:** as in the reflex tasks: radius 0.3 m, eye height 1.6 m, 2 m/s, starts with the view
pitched 15° down. Walls stop the player at any height (no climbing onto anything).

**Milestones: four hard steps.** Each task has 4 milestones, and each one marks a step that
takes finding something out:
- The 4th milestone is success: standing on the green field.
- The field lies right behind the last hard step (the last door, the last bridge piece, the
  last portal). The walk to it is short and easy, so milestone 4 stands for that last step.
- Progress = milestones / 4.

**Time limit:** 180 s for all five, longer than the reflex tasks' 120 s because the slow agent
(about 4 s per call) gets only about 30 calls in 120 s. The pilots should set the final value.

**Task sentence:** *"Walk onto the green field."* in P1, P3, P4, P5. P2 has its own sentence,
because it needs an object brought to the green pad.

**Seeds:** the seed decides what each thing does (which token opens which door, what each
machine does, which plate moves which piece, where each portal leads) and where things stand.
Every layout is generated so that it can be solved.

## 2. The tasks

### P1 Token doors (`p1_doors`)

Four rooms in a row, each closed by a grey door, then the green field. Tokens (small objects:
6 shapes × 5 colours, all different) stand on grey stands by the side walls.

- **A stand:** walking into it takes its token. If the player already carries one, the two are
  swapped. An empty stand takes the carried token.
- **A door:** walking into it with the right token opens it (it sinks into the floor in 0.5 s)
  and uses the token up. With any other token, or none, the door only shakes.
- **Which token opens which door** comes from the seed. Nothing on a door or token says it.

Each door is harder than the one before:

| Room | Tokens | What they open |
|---|---|---|
| 1 | 2 | one opens door 1 |
| 2 | 3 | one opens door 2, two open nothing |
| 3 | 3 | one opens door 3, one opens door 4, one opens nothing |
| 4 | 2 | nothing: the key to door 4 has to be fetched back from room 3 |

**Milestones:** doors 1, 2 and 3 open; 4 = on the green field behind door 4. Room 4 tests
memory and planning: the agent has to remember what it left in room 3.

### P2 Workshop (`p2_workshop`)

Sentence: *"Bring an object like the one floating above the green pad onto the green pad."*

One room, 8 × 8 m:
- **The order:** an object floats above a green pad by the right wall. It always has a dark
  ball on top and stands on a dark round base, in one of 4 colours and 4 shapes.
- **Stands:** two dark stands by the left wall hand out small plain white objects (a cube, a
  sphere). Walking into a stand while carrying something swaps it for a fresh white object.
- **Machines:** five grey machines by the far wall, each with a white symbol on its front
  (circle, cross, triangle, square, diamond). Walking into a machine with an object puts it in.
  The light strip on its front blinks for 2 s, then stays white, and the changed object lies on
  top. Walking into the machine with empty hands takes it. Walking into it while carrying an
  object swaps the two: you take the finished object, and yours goes in and is worked on. So a
  finished object nobody wants never blocks a machine. While a machine works, it takes nothing.
- **What the machines do** (the seed decides which machine is which; the symbols say nothing):
  - paints the order's colour;
  - makes the order's shape;
  - puts a dark ball on top of an object;
  - puts it on a base;
  - a decoy: paints another colour or makes another shape.
- **Four machines needed:** a white object has none of the order's four properties, and each
  machine adds at most one, so the order always takes four machine runs.
- **Delivery:** walking onto the pad with the ordered object is success. With anything else,
  the floating order shakes, so the player knows the pad noticed it and the object is wrong.

**Milestones:** k = 1, 2, 3: taking an object from a machine that has k of the order's four
properties (colour, shape, ball on top, base); 4 = delivering the ordered object (the 4th property
plus a short walk to the pad). Putting an object into a machine earns nothing.

### P3 Plates and bridges (`p3_bridges`)

Four pits (1.5 m deep) lie in a row between the start and the green field, with an island
(2.5 m deep) between each two:

    start | gap 1 | island 1 | gap 2 | island 2 | gap 3 | island 3 | gap 4 | green field

- **The gaps get longer:** gap k is k bridge tiles long (1, 2, 3, 4 tiles; each 1.6 m wide and
  2.2 m long). A tile is either up (level with the floor) or sunk into the pit. All start down.
  The player can walk out onto the raised tiles of a half-built bridge.
- **Plates:** the platform before gap k has k coloured plates in a row (1 on the start, 2, 3 and
  4 on the islands), off the walkway in the middle. They act only on that gap. Stepping onto a
  plate flips the tiles it controls: those that are down rise, those that are up sink. Standing
  on it does nothing more; stepping on it again undoes it.
- **The seed** decides which tiles each plate flips. Every gap is checked: exactly one set of
  plates raises all its tiles; with 2 or more plates that set is never all of them, and with 3
  or more it is never a single plate. So gap 1 shows what a plate does, gap 2 has a decoy plate,
  and gaps 3 and 4 need the right combination (2 or 3 of 4 plates in gap 4).
- **No jumping across:** a tile is longer than a running jump (about 1.8 m), so a missing tile
  can't be jumped over.
- **Falling** into a pit counts as a hit: the player goes back to the platform it last stood on,
  and movement is ignored for 0.5 s. The tiles stay as they are.

**Milestones:** 1–3 = standing on island 1, 2, 3 for the first time; 4 = on the green field just
past gap 4. Each milestone is one more gap closed, and each gap is longer and has more plates
than the one before.

### P4 Push blocks (`p4_blocks`)

Three rooms on a grid of 1 m cells, each closed by a grey door, then the green field.

- **Pushing:** walking into a wooden block (0.9 m) pushes it one cell away (in 0.25 s) if the
  cell behind it is free, so walking on keeps pushing it. Blocks can't be pulled. A push counts
  only when the player stands roughly behind the block (within 0.45 m of its middle line) and
  walks towards it.
- **Plates and doors:** dark plates lie on the floor. A door opens for good once blocks stand on
  all plates of its room.

  | Room | Blocks and plates | Pushes needed |
  |---|---|---|
  | 1 | 1 | 2–6 |
  | 2 | 1 | 4–10 |
  | 3 | 2 | 4–14 |

- **Reset tile:** a white tile with a black ring in each room puts that room's blocks back where
  they started. Blocks can't be pushed onto it, through doors, or into the doorway.
- **The seed** places blocks and plates. A search over pushes checks that every layout can be
  solved with the number of pushes above and that the doorway stays reachable.

**Milestones:** 1 = door 1 opens; 2 = door 2 opens; 3 = a block on a plate in room 3; 4 = on the
green field behind door 3.

### P5 Portals (`p5_portals`)

Six closed rooms (6 × 6 m) that look alike except for the colour of the floor.

- **Portals:** each room has two dark openings in its far wall, each marked with an object above
  it. The green room has one. Walking into a portal puts the player into another room, at its
  back, facing that room's portals.
- **Where each portal leads** comes from the seed. The marks say nothing about it, and the two
  portals of a room lead to different rooms.
- **Distance:** the green room is exactly 4 portals from the start at best, and other portals
  lead back or sideways. So the player has to remember where the portals it tried led.

**Milestones:** 1–3 = first time in a room 3, 2, 1 portals from the green room; 4 = on the green
field (1.2 × 1.2 m) after the last portal.

## 3. Solvability (R2) and the random agent

- **Scripted solver:** `web/test/plan_solver.ts` reads the true state and solves every task on
  seeds 1–8. No episode needs more than half the time limit; on seed 1 the times are P1 27.0 s,
  P2 21.2 s, P3 29.8 s, P4 24.4 s, P5 11.4 s.
- **Replay:** every solved episode replays to the same end state.
- **Random agent:** it plays as `python/rapid3d/agents/random_agent.py` does (1–2 keys, a turn of
  up to 90°, held 0.2–5 s). Its results over 200 seeds:

| Task | Wins of 200 | Episodes ending with 0 / 1 / 2 / 3 / 4 milestones |
|---|---|---|
| P1 | 0 | 61 / 120 / 17 / 2 / 0 |
| P2 | 0 | 48 / 107 / 39 / 6 / 0 |
| P3 | 0 | 108 / 82 / 10 / 0 / 0 |
| P4 | 0 | 170 / 30 / 0 / 0 / 0 |
| P5 | 0 | 51 / 100 / 42 / 7 / 0 |

- **The test bound** is at most 2 wins in 40 seeds, as for the reflex tasks.
- **Random agent progress:** it gets fairly far in some tasks, with mean progress about 0.29 in
  P5, 0.25 in P1, 0.24 in P2 and 0.11 in P3. The first milestones come from bumping into things
  (room 1 of P1 has only 2 tokens). Compare agents' progress with this floor, not with 0.

## 4. Open points

- Nobody has played the tasks yet (human check, time limit).
- P1's room 4 (key fetched back from room 3) may be too hard. The alternative is to put door 4's
  key in room 4.
- P3 counts falls as hits, although nothing is red. The alternative is a separate "fall" event.
- No combined versions yet.

## 5. Changes after playing

- **P2 (2026-12-14):** the first human try failed. A finished object left on the "large"
  machine blocked it, because it only gave the object to empty hands, and hands are never empty
  except right after using a machine. Machines now swap: walking in with an object takes the
  finished one and puts yours in.
- **P2, same try:** the player stood on the pad 25 times holding a purple cone on a base, while
  the order was a *large* purple cone on a base. Size could not be judged, because the order
  floats with nothing to compare it to and the carried object is drawn at a fixed size; and a
  wrong object got no reaction. "Large" was replaced by a dark ball on top, which can be seen at
  any distance and on the carried object, and the order now shakes when a wrong object is
  brought.
- **P3 (2026-12-14):** the first design had one pit with a bridge of four pieces and all plates
  before it. A player can only stand on a piece that is up, so one either got over the whole
  bridge or not at all, and the milestones for pieces 1–3 came almost for free with the 4th. P3
  now has four gaps with islands between them and plates on each island, and a plate moves only
  nearby gaps, so each milestone is one more gap closed from where the player stands.
- **P3, second review (same day):** still too easy: every gap was one tile, and going ahead was
  always one plate. Now the gaps grow (1, 2, 3, 4 tiles) and so does the number of plates before
  them (1, 2, 3, 4), and each gap needs a particular set of its plates.
