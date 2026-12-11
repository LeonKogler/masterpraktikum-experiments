// A scripted solver for the reflex courses (requirement R2: every task can be solved by a
// scripted solver). It reads the true state, which no agent gets. For each section it stands
// at the edge of the zone before it (not in R3, whose zones are not safe), then tries waiting
// 0, 1, 2, ... ticks followed by a simple crossing rule of the task, each on a copy of the
// world (CourseWorld.fork), and keeps the first plan that reaches the next zone without a hit.

import { type TickInput } from "../src/platform/input.ts";
import { type TaskSpec } from "../src/platform/task.ts";
import { type CourseWorld, RADIUS, SECTIONS } from "../src/tasks/common/course.ts";
import { BARREL } from "../src/tasks/r3_barrels/task.ts";
import { SWEEPER, sweeperAngle } from "../src/tasks/r5_sweeper/task.ts";

const input = (keys: string[], jump = false): TickInput => ({ keys: new Set(keys), yaw: 0, pitch: 0, pressed: new Set(jump ? ["space"] : []) });
const IDLE = input([]);
const FORWARD = input(["w"]);

interface Strategy {
  /** x to stand at and cross along; several are tried in order */
  lanes: number[];
  /** input for the next tick while crossing section k */
  cross(w: CourseWorld, k: number): TickInput;
  /** longest wait worth trying (the period of the section's hazard) */
  maxWait: number;
  /** walk to the edge of the zone first (false where the zones are not safe) */
  approach?: boolean;
}

const sectionState = (w: CourseWorld, k: number) => w.sections[k - 1].state(w.tick) as Record<string, unknown>;

const STRATEGIES: Record<string, Strategy> = {
  r1_sliders: { lanes: [1.7, -1.7], maxWait: 960, cross: () => FORWARD },
  r4_gates: { lanes: [0], maxWait: 150, cross: () => FORWARD },
  r2_ferry: {
    lanes: [0],
    maxWait: 960,
    // walk to the middle of the platform, ride, walk off when it waits at the far edge
    cross(w, k) {
      const a = w.lay.sectionStart[k - 1];
      const off = sectionState(w, k).offset as number;
      return w.s <= a + off + 1.0 || off === 2 ? FORWARD : IDLE;
    },
  },
  r3_barrels: {
    lanes: [0],
    maxWait: 60,
    approach: false,
    // walk the middle lane; jump when a barrel in it is about 20 ticks from touching
    cross(w) {
      const barrels = (w.hazard!.state(w.tick) as { barrels: { lane: number; s: number; v: number }[] }).barrels;
      const soon = barrels.some((b) => {
        if (b.lane !== 1) return false;
        const gap = b.s - BARREL.radius - (w.s + RADIUS);
        return gap > 0 && gap / ((b.v + 2) / 60) <= 20;
      });
      const keys = ["w"];
      if (w.player.x < -0.02) keys.push("d");
      else if (w.player.x > 0.02) keys.push("a");
      return input(keys, soon && w.player.grounded);
    },
  },
  r5_sweeper: {
    lanes: [1.2, -1.2],
    maxWait: 150,
    // walk 1.2 m beside the post; jump when an arm is about 12 ticks from reaching the body
    cross(w, k) {
      const a = w.lay.sectionStart[k - 1];
      const mid = a + w.lay.sectionLength / 2;
      const st = sectionState(w, k);
      const phase = st.phase as number, arms = st.arms as number, turn = st.turn_ticks as number;
      const px = w.player.x, ps = w.s - mid;
      const rho = Math.hypot(px, ps);
      const reach = RADIUS + SWEEPER.thick / 2;
      let soon = false;
      if (rho < SWEEPER.arm + reach) {
        const half = Math.asin(Math.min(1, reach / rho));
        const phi = Math.atan2(ps, px);
        const perTick = (2 * Math.PI) / turn;
        const th = sweeperAngle(w.tick, phase, turn);
        for (let i = 0; i < arms; i++) {
          let d = (phi - th - (2 * Math.PI * i) / arms) % (2 * Math.PI);
          if (d < 0) d += 2 * Math.PI;
          const tc = (d - half) / perTick;
          if (tc >= 0 && tc <= 12) soon = true;
        }
      }
      return input(["w"], soon && w.player.grounded);
    },
  },
};

const step = (w: CourseWorld, i: TickInput) => w.step(i, w.tick + 1);

/** Inputs that walk to (lane, edge of the zone before section k), standing still at the end. */
function approach(w: CourseWorld, k: number, lane: number): TickInput[] {
  const target = w.lay.sectionStart[k - 1] - 0.35;
  const out: TickInput[] = [];
  for (let n = 0; n < 600; n++) {
    const keys: string[] = [];
    if (w.player.x < lane - 0.02) keys.push("d");
    else if (w.player.x > lane + 0.02) keys.push("a");
    if (w.s < target - 0.02) keys.push("w");
    if (!keys.length) break;
    const i = input(keys);
    step(w, i);
    out.push(i);
  }
  return out;
}

/** The plan for section k from the world's current state, or null if none was found. */
function planSection(world: CourseWorld, k: number, st: Strategy): TickInput[] | null {
  for (const lane of st.lanes) {
    const plan = planLane(world, k, st, lane);
    if (plan) return plan;
  }
  return null;
}

function planLane(world: CourseWorld, k: number, st: Strategy, lane: number): TickInput[] | null {
  const base = world.fork();
  const prefix = st.approach === false ? [] : approach(base, k, lane);
  for (let wait = 0; wait <= st.maxWait; wait++) {
    const f = base.fork();
    const seq = [...prefix];
    for (let n = 0; n < wait; n++) {
      step(f, IDLE);
      seq.push(IDLE);
    }
    for (let n = 0; n < 1200 && f.hits === world.hits; n++) {
      const i = st.cross(f, k);
      step(f, i);
      seq.push(i);
      if (f.hits === world.hits && f.reached >= k) return seq;
    }
  }
  return null;
}

/** Inputs per tick (index = tick - 1) that solve the task on this seed, or null. */
export function solve(task: TaskSpec, seed: number): TickInput[] | null {
  const st = STRATEGIES[task.id];
  if (!st) throw new Error(`no strategy for ${task.id}`);
  const world = task.create(seed) as CourseWorld;
  const all: TickInput[] = [];
  for (let k = 1; k <= SECTIONS; k++) {
    const seq = planSection(world, k, st);
    if (!seq) return null;
    for (const i of seq) step(world, i);
    all.push(...seq);
  }
  return all;
}
