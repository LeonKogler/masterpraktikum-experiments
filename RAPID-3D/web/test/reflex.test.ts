// The reflex tasks: jumping, hits and respawn, milestones, and solvability (R2): a scripted
// solver solves every task without a hit, an idle and a random agent do not.
import assert from "node:assert/strict";
import { test } from "node:test";
import { Episode } from "../src/platform/episode.ts";
import { HeldInput, type InputSource, type TickInput } from "../src/platform/input.ts";
import { EventLog } from "../src/platform/log.ts";
import { replay } from "../src/platform/replay.ts";
import { Rng } from "../src/platform/rng.ts";
import { type TaskSpec } from "../src/platform/task.ts";
import { type CourseWorld, FREEZE_TICKS, START_PITCH } from "../src/tasks/common/course.ts";
import r1 from "../src/tasks/r1_sliders/task.ts";
import r2 from "../src/tasks/r2_ferry/task.ts";
import r3 from "../src/tasks/r3_barrels/task.ts";
import { BARREL, schedule } from "../src/tasks/r3_barrels/task.ts";
import r4 from "../src/tasks/r4_gates/task.ts";
import { OPEN_TICKS, gateClosed } from "../src/tasks/r4_gates/task.ts";
import r5 from "../src/tasks/r5_sweeper/task.ts";
import { solve } from "./course_solver.ts";

const TASKS: TaskSpec[] = [r1, r2, r3, r4, r5];
/** Most wins of the random agent in 40 seeds. R1 is the easiest task and the random agent
 *  wanders through it in about 6-12% of the episodes (it keeps its progress after hits); that
 *  is an open trade-off (docs/reflex_tasks.md), so R1 has its own, looser bound. */
const RANDOM_WINS = (id: string) => (id === "r1_sliders" ? 6 : 2);
const SEEDS = [1, 2, 3, 4, 5];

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

/** Drive an episode with acts at given ticks, as the gateway does. */
function acts(task: TaskSpec, seed: number, plan: Record<number, string[]>, ticks: number) {
  const input = new HeldInput();
  const ep = new Episode({ task, seed, mode: "agent" }, input, new EventLog(() => 0));
  const ys: number[] = [];
  while (!ep.end && ep.tick < ticks) {
    if (plan[ep.tick]) input.set(plan[ep.tick]);
    ep.step();
    ys.push((ep.world as CourseWorld).player.y);
  }
  return { ep, ys };
}

const jumps = (ys: number[]) => ys.filter((y, i) => y > 0 && (i === 0 || ys[i - 1] === 0)).length;

test("a jump peaks at about 1 m and lasts about 0.92 s; holding the key does not jump again", () => {
  const { ys } = acts(r1, 1, { 0: ["space"] }, 200);
  const peak = Math.max(...ys);
  const air = ys.filter((y) => y > 0).length;
  assert.ok(Math.abs(peak - 1.0) < 0.02, `peak ${peak}`);
  assert.ok(Math.abs(air - 55) <= 2, `${air} ticks in the air`);
  assert.equal(jumps(ys), 1, "space held for 200 ticks is one jump");
});

test("every act that holds space is one jump; a press shortly before landing jumps on landing", () => {
  assert.equal(jumps(acts(r1, 1, { 0: ["space"], 100: ["space"] }, 250).ys), 2);
  const { ys } = acts(r1, 1, { 0: ["s", "space"], 50: ["s", "space"] }, 200);   // second press 5 ticks before landing
  assert.equal(jumps(ys), 2);
  const firstLanding = ys.findIndex((y, i) => i > 0 && y === 0 && ys[i - 1] > 0);
  assert.ok(ys[firstLanding + 1] > 0, "jumps again right after landing");
});

test("only the task's press keys reach the world and the log", () => {
  const { ep } = acts(r1, 1, { 0: ["w"], 10: ["w"] }, 20);
  assert.equal(ep.log.events.filter((e) => e.type === "input" && e.pressed).length, 0);
  const { ep: ep2 } = acts(r1, 1, { 0: ["w", "space"] }, 5);
  assert.deepEqual(ep2.log.events.find((e) => e.type === "input")?.pressed, ["space"]);
});

test("a hit puts the player back to the last zone reached, keeps the clock and freezes movement for 0.5 s", () => {
  // walk straight at the first gate: it hits sooner or later, since the doors are closed 60% of the time
  const ep = new Episode({ task: r4, seed: 1, mode: "agent" }, new Scripted(Array(3000).fill({ keys: new Set(["w"]), yaw: 0, pitch: 0 })), new EventLog(() => 0));
  let hitTick = 0;
  ep.onHit = (t) => { hitTick ||= t; };
  while (!ep.end && !hitTick) ep.step();
  assert.ok(hitTick > 0, "walking into the doors is a hit");
  const w = ep.world as CourseWorld;
  assert.equal(w.s, w.lay.zoneStart[w.reached] + 1, "back in the middle of the last zone reached");
  assert.equal(w.player.pitch, START_PITCH);
  assert.equal(w.frozen, FREEZE_TICKS);
  const s = w.s;
  for (let i = 0; i < FREEZE_TICKS; i++) ep.step();
  assert.equal(w.s, s, "the held w does nothing while frozen");
  ep.step();
  assert.ok(w.s > s, "and moves again after");
  const hit = ep.log.events.find((e) => e.type === "hit")!;
  assert.equal(hit.hazard, "gate");
  assert.equal(hit.section, w.reached + 1);
  assert.equal(ep.hits, 1);
});

test("the gates are open 1.6, 1.3, 1.0, 0.8 s every 2.5 s", () => {
  const open = OPEN_TICKS.map((o) => Array.from({ length: 150 }, (_, t) => gateClosed(t, 0, o)).filter((c) => c === 0).length);
  assert.deepEqual(open, [96, 78, 60, 48]);
});

test("the barrel schedule is random but keeps its gaps, and is the same for the same seed", () => {
  for (let seed = 1; seed <= 20; seed++) {
    const sp = schedule(new Rng(seed), 7800);
    assert.deepEqual(sp, schedule(new Rng(seed), 7800));
    const gaps = sp.slice(1).map((b, i) => b.tick - sp[i].tick);
    assert.ok(gaps.every((g) => g >= BARREL.gapTicks[0]), `seed ${seed}`);
    assert.ok(new Set(gaps).size > 20, "the gaps vary");
    const mean = (sp[sp.length - 1].tick - sp[0].tick) / gaps.length;
    assert.ok(mean > 50 && mean < 75, `mean gap ${mean}`);
    for (let l = 0; l < 3; l++) {
      const ticks = sp.filter((b) => b.lane === l).map((b) => b.tick);
      assert.ok(ticks.length > 20, `lane ${l} used`);
      ticks.slice(1).forEach((t, i) => assert.ok(t - ticks[i] >= BARREL.sameLaneTicks));
    }
  }
});

for (const task of TASKS) {
  test(`${task.id}: the scripted solver solves seeds ${SEEDS.join(", ")} without a hit, and the episode replays`, () => {
    for (const seed of SEEDS) {
      const inputs = solve(task, seed);
      assert.ok(inputs, `no plan for seed ${seed}`);
      const ep = episode(task, seed, new Scripted(inputs));
      assert.equal(ep.end?.reason, "success", `seed ${seed}`);
      assert.equal(ep.end?.hits, 0);
      assert.equal(ep.end?.progress, 1);
      assert.deepEqual(ep.log.events.filter((e) => e.type === "milestone").map((e) => e.k), [1, 2, 3, 4]);
      const json = JSON.parse(JSON.stringify(ep.log.events));
      const { episode: again, original } = replay(task, json);
      assert.deepEqual(again.end, ep.end);
      assert.deepEqual(again.world.state(), original?.state);
    }
  });

  test(`${task.id}: an idle agent gets nothing; a random agent solves at most ${RANDOM_WINS(task.id)} of 40 seeds`, () => {
    const idle = episode(task, 1, new Scripted([]));
    assert.deepEqual([idle.end?.reason, idle.end?.progress, idle.end?.hits], ["time_limit", 0, 0]);
    // As python/rapid3d/agents/random_agent.py: 1-2 keys, a turn of up to 90 degrees, held
    // 200-5000 ms.
    let wins = 0;
    for (let seed = 1; seed <= 40; seed++) {
      const rng = new Rng(seed * 101);
      const plan: TickInput[] = [];
      while (plan.length < task.timeLimitS * 60) {
        const keys = rng.shuffle(["w", "a", "s", "d", "space"]).slice(0, rng.int(1, 2));
        const n = Math.round(rng.range(0.2, 5) * 60);
        plan.push({ keys: new Set(keys), yaw: rng.range(-90, 90), pitch: 0, pressed: new Set(keys) });
        for (let i = 1; i < n; i++) plan.push({ keys: new Set(keys), yaw: 0, pitch: 0 });
      }
      if (episode(task, seed, new Scripted(plan)).end?.success) wins += 1;
    }
    assert.ok(wins <= RANDOM_WINS(task.id), `random agent solved ${wins} of 40`);
  });
}
