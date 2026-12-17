// The planning tasks: their rules (touching, carrying, doors, machines, plates, pushing,
// portals) and solvability (R2): a scripted solver solves every task within its time limit,
// an idle and a random agent do not.
import assert from "node:assert/strict";
import { test } from "node:test";
import { Episode } from "../src/platform/episode.ts";
import { type InputSource, type TickInput } from "../src/platform/input.ts";
import { EventLog } from "../src/platform/log.ts";
import { replay } from "../src/platform/replay.ts";
import { Rng } from "../src/platform/rng.ts";
import { type TaskSpec } from "../src/platform/task.ts";
import { type RoomWorld, itemName, sameItem } from "../src/tasks/common/rooms.ts";
import p1, { DoorsWorld, doorZ } from "../src/tasks/p1_doors/task.ts";
import p2, { WORK_TICKS, WorkshopWorld, apply, matches } from "../src/tasks/p2_workshop/task.ts";
import p3, { BridgesWorld, GAPS, TILE, gapLength, gapSolutions, gapStart, platformMid, tiles } from "../src/tasks/p3_bridges/task.ts";
import p4, { BlocksWorld, ENTRY, ROOMS, cellCentre, solveRoom } from "../src/tasks/p4_blocks/task.ts";
import p5, { PortalsWorld, START_DISTANCE, distances } from "../src/tasks/p5_portals/task.ts";
import { solvePlanning } from "./plan_solver.ts";

const TASKS: TaskSpec[] = [p1, p2, p3, p4, p5];
const SEEDS = [1, 2, 3, 4, 5, 6, 7, 8];
/** As for the reflex tasks: a random agent may win at most 2 of 40 seeds (about 0-2% over 200
 *  seeds, docs/planning_tasks.md). */
const RANDOM_WINS = 2;

class Scripted implements InputSource {
  private readonly inputs: TickInput[];
  constructor(inputs: TickInput[]) {
    this.inputs = inputs;
  }
  next(tick: number): TickInput {
    return this.inputs[tick - 1] ?? { keys: new Set(), yaw: 0, pitch: 0 };
  }
}

function episode(task: TaskSpec, seed: number, input: InputSource): Episode {
  const ep = new Episode({ task, seed, mode: "agent" }, input, new EventLog(() => 0));
  while (!ep.end) ep.step();
  return ep;
}

const W: TickInput = { keys: new Set(["w"]), yaw: 0, pitch: 0 };
const IDLE: TickInput = { keys: new Set(), yaw: 0, pitch: 0 };
const run = (w: RoomWorld, i: TickInput, n = 1) => { for (let k = 0; k < n; k++) w.step(i, w.tick + 1); };
/** Turn to face (x, z), then walk until `done` or n ticks. */
function walk(w: RoomWorld, x: number, z: number, n = 600, done = () => false): void {
  for (let k = 0; k < n && !done(); k++) {
    const want = (Math.atan2(x - w.player.x, -(z - w.player.z)) * 180) / Math.PI;
    if (Math.hypot(x - w.player.x, z - w.player.z) < 0.04) return;
    run(w, { keys: new Set(["w"]), yaw: want - w.player.yaw, pitch: 0 });
  }
}

test("every seed gives a layout quickly, and the same seed the same layout", () => {
  for (const task of TASKS) {
    const t0 = performance.now();
    for (let seed = 1; seed <= 100; seed++) task.create(seed);
    assert.ok(performance.now() - t0 < 5000, `${task.id}: 100 layouts took ${performance.now() - t0} ms`);
    assert.deepEqual(task.create(42).state(), task.create(42).state());
    const states = new Set(Array.from({ length: 10 }, (_, i) => JSON.stringify(task.create(i + 1).state())));
    assert.ok(states.size >= 8, `${task.id}: seeds give different layouts`);
  }
});

test("P1: a wrong token or none only shakes the door; the right one opens it; pedestals swap tokens", () => {
  const w = new DoorsWorld(3);
  walk(w, 0, doorZ(1) + 0.2, 400);
  assert.equal(w.isOpen(1), false, "no token, no door");
  const [a, b] = w.pedestals.filter((p) => p.room === 1);
  const wrong = sameItem(a.item, w.keys[0]) ? b : a;
  const right = wrong === a ? b : a;
  const wrongItem = wrong.item;
  walk(w, Math.sign(wrong.x) * 1.6, wrong.z);
  walk(w, wrong.x, wrong.z, 300, () => w.carried !== null);
  assert.ok(sameItem(w.carried, wrongItem));
  assert.equal(wrong.item, null);
  walk(w, Math.sign(wrong.x) * 1.6, wrong.z);
  walk(w, Math.sign(right.x) * 1.6, right.z);
  walk(w, right.x, right.z, 300, () => sameItem(w.carried, w.keys[0]));
  assert.ok(sameItem(right.item, wrongItem), "the carried token was left on the pedestal");
  walk(w, 0, doorZ(1) + 0.8);
  walk(w, 0, doorZ(1), 300, () => w.isOpen(1));
  assert.equal(w.isOpen(1), true);
  assert.equal(w.carried, null, "the token is used up");
  assert.equal(w.reached, 1);
});

test("P1: four doors; the key to door 4 lies in room 3; room 4's tokens open nothing", () => {
  for (let seed = 1; seed <= 20; seed++) {
    const w = new DoorsWorld(seed);
    const where = (i: number) => w.pedestals.find((p) => sameItem(p.item, w.keys[i]))!.room;
    assert.deepEqual([0, 1, 2, 3].map(where), [1, 2, 3, 3]);
    assert.deepEqual([1, 2, 3, 4].map((r) => w.pedestals.filter((p) => p.room === r).length), [2, 3, 3, 2]);
  }
});

test("P2: a machine applies its effect after 2 s; the order needs four machines (colour, shape, ball on top, base); one is a decoy", () => {
  for (let seed = 1; seed <= 20; seed++) {
    const w = new WorkshopWorld(seed);
    const effects = w.machines.map((m) => m.effect);
    assert.equal(effects.length, 5);
    assert.ok(effects.some((e) => e.kind === "paint" && e.color === w.order.color));
    assert.ok(effects.some((e) => e.kind === "shape" && e.shape === w.order.shape));
    assert.ok(effects.some((e) => e.kind === "top") && effects.some((e) => e.kind === "base"));
    for (const raw of w.stands.map((x) => x.item)) {
      assert.equal(matches(raw, w.order), 0, "a white object has none of the order's properties");
      for (const e of effects) assert.ok(matches(apply(e, raw), w.order) <= 1, "one machine adds at most one");
    }
  }
  const w = new WorkshopWorld(1);
  walk(w, -2.6, -3);
  walk(w, -3.5, -3, 300, () => w.carried !== null);
  const raw = w.carried!;
  assert.equal(raw.color, "white");
  const m = w.machines[0];
  walk(w, -2.6, -3);
  walk(w, -1.5, -4.5);
  walk(w, m.x, -6.4);
  walk(w, m.x, -7.6, 300, () => w.carried === null);
  assert.equal(w.machineState(m), "working");
  assert.equal(w.reached, 0, "putting an object in earns nothing");
  walk(w, m.x, -6.4);
  walk(w, m.x, -7.6, 60);
  assert.equal(w.carried, null, "nothing to take while it works");
  const since = m.since;
  walk(w, m.x, -6.4);
  run(w, IDLE, Math.max(0, since + WORK_TICKS - w.tick));
  assert.equal(w.machineState(m), "done");
  walk(w, m.x, -7.6, 300, () => w.carried !== null);
  assert.equal(itemName(w.carried), itemName(apply(m.effect, raw)));
  assert.equal(w.reached, matches(w.carried!, w.order), "a point when the object has one of the order's properties");
  // a finished object never blocks a machine: walking in with an object swaps the two
  const first = w.carried!;
  walk(w, m.x, -6.4);
  walk(w, m.x, -7.6, 300, () => w.carried === null);
  run(w, IDLE, WORK_TICKS);
  walk(w, -2.6, -6.4);
  walk(w, -2.6, -3);
  walk(w, -3.5, -3, 300, () => w.carried?.color === "white");
  const fresh = w.carried!;
  walk(w, -2.6, -3);
  walk(w, -1.5, -4.5);
  walk(w, m.x, -6.4);
  walk(w, m.x, -7.6, 300, () => w.carried?.color !== "white");
  assert.equal(itemName(w.carried), itemName(apply(m.effect, first)), "took the finished object");
  assert.equal(itemName(m.item), itemName(apply(m.effect, fresh)), "and the carried one went in");
  assert.equal(w.machineState(m), "working");
});

test("P3: gap k has k tiles and k plates; one set of plates closes it; falling goes back to the last platform; a tile cannot be jumped", () => {
  for (let seed = 1; seed <= 50; seed++) {
    const w = new BridgesWorld(seed);
    for (let k = 0; k < GAPS; k++) {
      const n = tiles(k);
      const masks = w.plates.filter((pl) => pl.platform === k).map((pl) => pl.mask);
      assert.equal(masks.length, n, `seed ${seed}: ${n} plates before gap ${k + 1}`);
      assert.equal(w.up[k], 0, "all tiles start down");
      const sols = gapSolutions(masks, n);
      assert.equal(sols.length, 1, `seed ${seed} gap ${k + 1}: one set of plates closes it`);
      if (n >= 2) assert.ok(sols[0].length < n, `seed ${seed} gap ${k + 1}: not all plates`);
      if (n >= 3) assert.ok(sols[0].length > 1, `seed ${seed} gap ${k + 1}: not one plate`);
    }
  }
  assert.deepEqual([0, 1, 2, 3].map(gapLength), [TILE, 2 * TILE, 3 * TILE, 4 * TILE], "the gaps get longer");
  // the one plate on the start raises gap 1; stepping on it again sinks it
  const w = new BridgesWorld(1);
  const [px, pz] = [(w.plates[0].rect.x0 + w.plates[0].rect.x1) / 2, (w.plates[0].rect.z0 + w.plates[0].rect.z1) / 2];
  walk(w, px, pz);
  assert.ok(w.closed(0));
  run(w, IDLE, 30);
  assert.ok(w.closed(0), "standing on it does not flip again");
  walk(w, px, pz + 1);
  walk(w, px, pz);
  assert.equal(w.up[0], 0, "stepping on it again undoes it");
  // into the pit: back to the platform last stood on
  const v = new BridgesWorld(1);
  walk(v, 0, gapStart(0) - 1, 400, () => v.hits > 0);
  assert.equal(v.hits, 1);
  assert.deepEqual([v.player.x, v.player.z], [0, platformMid(0)]);
  // reach island 1, walk out onto gap 2's first tile, fall at its missing second tile: back on island 1
  const i1 = new BridgesWorld(1);
  i1.up[0] = 1;
  i1.up[1] = 1;
  walk(i1, 0, platformMid(1));
  assert.equal(i1.reached, 1);
  walk(i1, 0, gapStart(1) - TILE - 1, 600, () => i1.hits > 0);
  assert.deepEqual([i1.hits, i1.player.z, i1.reached], [1, platformMid(1), 1]);
  // a running jump from the edge does not cross a missing tile
  const j = new BridgesWorld(1);
  walk(j, 0, gapStart(0) + 0.35);
  run(j, { ...W, pressed: new Set(["space"]) });
  run(j, W, 120);
  assert.equal(j.hits, 1, `jumped a ${TILE} m tile`);
});

test("P4: walking into a block pushes it one cell; walls stop it; the ring tile resets the room", () => {
  for (let seed = 1; seed <= 30; seed++) {
    const w = new BlocksWorld(seed);
    assert.deepEqual(w.plates.map((p) => p.length), [1, 1, 2]);
    for (let i = 0; i < ROOMS; i++) {
      const sol = solveRoom(i, w.blocks.filter((b) => b.room === i).map((b) => b.cell), w.plates[i], ENTRY[i]);
      assert.ok(sol && sol.length >= [2, 4, 4][i], `seed ${seed} room ${i + 1}`);
    }
  }
  const w = new BlocksWorld(1);
  const b = w.blocks[0];
  const start = b.cell;
  // stand behind the block on a free side and push
  const sol = solveRoom(0, [b.cell], w.plates[0], [2, 0])!;
  const { cell, dir } = sol[0];
  assert.deepEqual(cell, start);
  const behind = cellCentre([cell[0] - dir[0], cell[1] - dir[1]]);
  // walk around via cell centres is the solver's job; here: teleport behind it
  w.player.x = behind[0];
  w.player.z = behind[1];
  walk(w, ...cellCentre(cell), 120, () => b.cell !== start);
  assert.deepEqual(b.cell, [start[0] + dir[0], start[1] + dir[1]]);
  run(w, IDLE, 20);
  // reset tile
  w.player.x = cellCentre([0, 0])[0] + 1;
  w.player.z = cellCentre([0, 0])[1];
  run(w, IDLE);
  walk(w, ...cellCentre([0, 0]), 120);
  assert.deepEqual(b.cell, start, "back where it started");
});

test("P5: portals lead where the seed says; the green room is 4 portals from the start", () => {
  for (let seed = 1; seed <= 50; seed++) {
    const w = new PortalsWorld(seed);
    assert.equal(distances(w.portals)[0], START_DISTANCE);
  }
  const w = new PortalsWorld(2);
  const portal = w.portals[0];
  walk(w, portal.x, -5.3);
  walk(w, portal.x, -6.6, 120, () => w.room !== 0);
  assert.equal(w.room, portal.to);
  assert.equal(w.teleports, 1);
});

for (const task of TASKS) {
  test(`${task.id}: the scripted solver solves seeds ${SEEDS.join(", ")}, and the episode replays`, () => {
    for (const seed of SEEDS) {
      const inputs = solvePlanning(task, seed);
      const ep = episode(task, seed, new Scripted(inputs));
      assert.equal(ep.end?.reason, "success", `seed ${seed}`);
      assert.equal(ep.end?.hits, 0);
      assert.deepEqual(ep.log.events.filter((e) => e.type === "milestone").map((e) => e.k), [1, 2, 3, 4], `seed ${seed}`);
      assert.ok(ep.end!.time_ms < task.timeLimitS * 500, `seed ${seed}: the solver needs ${ep.end!.time_ms} ms, over half the limit`);
      const { episode: again, original } = replay(task, JSON.parse(JSON.stringify(ep.log.events)));
      assert.deepEqual(again.end, ep.end);
      assert.deepEqual(again.world.state(), original?.state);
    }
  });

  test(`${task.id}: an idle agent gets nothing; a random agent solves at most ${RANDOM_WINS} of 40 seeds`, () => {
    const idle = episode(task, 1, new Scripted([]));
    assert.deepEqual([idle.end?.reason, idle.end?.progress], ["time_limit", 0]);
    let wins = 0;
    let progress = 0;
    for (let seed = 1; seed <= 40; seed++) {
      const rng = new Rng(seed * 101);
      const plan: TickInput[] = [];
      while (plan.length < task.timeLimitS * 60) {
        const keys = rng.shuffle(["w", "a", "s", "d", "space"]).slice(0, rng.int(1, 2));
        const n = Math.round(rng.range(0.2, 5) * 60);
        plan.push({ keys: new Set(keys), yaw: rng.range(-90, 90), pitch: 0, pressed: new Set(keys) });
        for (let i = 1; i < n; i++) plan.push({ keys: new Set(keys), yaw: 0, pitch: 0 });
      }
      const ep = episode(task, seed, new Scripted(plan));
      if (ep.end?.success) wins += 1;
      progress += ep.end?.progress ?? 0;
    }
    console.log(`${task.id}: random agent mean progress ${(progress / 40).toFixed(3)}`);
    assert.ok(wins <= RANDOM_WINS, `random agent solved ${wins} of 40`);
  });
}
