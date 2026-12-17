// A scripted solver for the planning tasks (requirement R2). It reads the true state (which
// token opens which door, what each machine does, ...), which no agent gets, and walks straight
// to the things it needs, turning exactly towards each target. Controllers are generators: each
// yields the input for the next tick and reads the world again after the tick.

import { type TickInput } from "../src/platform/input.ts";
import { type TaskSpec } from "../src/platform/task.ts";
import { type RoomWorld, sameItem } from "../src/tasks/common/rooms.ts";
import { DOORS, DoorsWorld, FIELD as P1_FIELD, OPEN_TICKS as P1_OPEN, doorZ, roomMid } from "../src/tasks/p1_doors/task.ts";
import { type Machine, PAD, WorkshopWorld } from "../src/tasks/p2_workshop/task.ts";
import { BridgesWorld, GAPS, FIELD as P3_FIELD, gapSolutions, plateRow, tiles } from "../src/tasks/p3_bridges/task.ts";
import {
  BlocksWorld, type Cell, DIRS, DOOR_COL, DOOR_ROW, ENTRY, EXIT, FIELD as P4_FIELD, OPEN_TICKS as P4_OPEN, ROOMS, cellCentre, cellOf, roomCells,
  sameCell, solveRoom,
} from "../src/tasks/p4_blocks/task.ts";
import { DEPTH, GOAL_ROOM, PortalsWorld, fieldRect } from "../src/tasks/p5_portals/task.ts";

type Ctl = Generator<TickInput, void, void>;
const IDLE: TickInput = { keys: new Set(), yaw: 0, pitch: 0 };
const wrap = (a: number) => ((((a + 180) % 360) + 360) % 360) - 180;
const yawTo = (w: RoomWorld, x: number, z: number) => (Math.atan2(x - w.player.x, -(z - w.player.z)) * 180) / Math.PI;
const mid = (r: { x0: number; x1: number; z0: number; z1: number }): [number, number] => [(r.x0 + r.x1) / 2, (r.z0 + r.z1) / 2];

/** Walk straight to (x, z), within 4 cm. */
function* walkTo(w: RoomWorld, x: number, z: number, max = 1500): Ctl {
  for (let n = 0; n < max; n++) {
    if (Math.hypot(x - w.player.x, z - w.player.z) <= 0.04) return;
    yield { keys: new Set(["w"]), yaw: wrap(yawTo(w, x, z) - w.player.yaw), pitch: 0 };
  }
  throw new Error(`stuck walking to (${x}, ${z}) at (${w.player.x}, ${w.player.z}), tick ${w.tick}`);
}

/** Walk towards (x, z) until `done()` (for walking into things). */
function* walkUntil(w: RoomWorld, x: number, z: number, done: () => boolean, max = 600): Ctl {
  for (let n = 0; n < max; n++) {
    if (done()) return;
    yield { keys: new Set(["w"]), yaw: wrap(yawTo(w, x, z) - w.player.yaw), pitch: 0 };
  }
  throw new Error(`walking towards (${x}, ${z}): condition not met by tick ${w.tick}`);
}

function* waitFor(done: () => boolean, max = 1200): Ctl {
  for (let n = 0; n < max && !done(); n++) yield IDLE;
}

function* p1(w: DoorsWorld): Ctl {
  const roomOf = () => Math.min(DOORS + 1, Math.max(1, Math.ceil(-w.player.z / 5)));
  function* toRoom(k: number): Ctl {
    yield* walkTo(w, 0, roomMid(roomOf()));
    yield* walkTo(w, 0, roomMid(k));
  }
  for (let k = 1; k <= DOORS; k++) {
    const key = w.keys[k - 1];
    const ped = w.pedestals.find((p) => sameItem(p.item, key))!;
    yield* toRoom(ped.room);
    yield* walkTo(w, Math.sign(ped.x) * 1.6, ped.z);
    yield* walkUntil(w, ped.x, ped.z, () => sameItem(w.carried, key));
    yield* walkTo(w, Math.sign(ped.x) * 1.6, ped.z);
    yield* toRoom(k);
    yield* walkTo(w, 0, doorZ(k) + 0.7);
    yield* walkUntil(w, 0, doorZ(k), () => w.isOpen(k));
    const t = w.tick;
    yield* waitFor(() => w.tick > t + P1_OPEN);
  }
  yield* walkTo(w, 0, roomMid(DOORS + 1));
  yield* walkTo(w, ...mid(P1_FIELD));
}

function* p2(w: WorkshopWorld): Ctl {
  const front = (m: Machine): [number, number] => [m.x, m.rect.z1 + 0.8];
  yield* walkTo(w, -2.6, -3);
  yield* walkUntil(w, -3.5, -3, () => w.carried !== null);
  yield* walkTo(w, -2.6, -3);
  yield* walkTo(w, -1.5, -4.5);
  const paint = w.machines.find((m) => m.effect.kind === "paint" && m.effect.color === w.order.color)!;
  const shape = w.machines.find((m) => m.effect.kind === "shape" && m.effect.shape === w.order.shape)!;
  const top = w.machines.find((m) => m.effect.kind === "top")!;
  const base = w.machines.find((m) => m.effect.kind === "base")!;
  for (const m of [paint, shape, top, base]) {
    yield* walkTo(w, ...front(m));
    yield* walkUntil(w, m.x, m.rect.z0, () => w.carried === null);
    yield* walkTo(w, ...front(m));
    yield* waitFor(() => w.machineState(m) === "done");
    yield* walkUntil(w, m.x, m.rect.z0, () => w.carried !== null);
    yield* walkTo(w, ...front(m));
  }
  yield* walkTo(w, ...mid(PAD));
}

function* p3(w: BridgesWorld): Ctl {
  for (let k = 0; k < GAPS; k++) {
    const plates = w.plates.filter((pl) => pl.platform === k);
    const behind = plateRow(k) + 0.8;
    for (const i of gapSolutions(plates.map((pl) => pl.mask), tiles(k))[0]) {
      const [x, z] = mid(plates[i].rect);
      yield* walkTo(w, x, behind);
      yield* walkTo(w, x, z);
      yield* walkTo(w, x, behind);
    }
    yield* walkTo(w, 0, behind);
    yield* walkTo(w, 0, k + 1 < GAPS ? plateRow(k + 1) + 0.8 : P3_FIELD.z1 - 0.8);
  }
  yield* walkTo(w, ...mid(P3_FIELD));
}

function* p4(w: BlocksWorld): Ctl {
  const k = (c: Cell) => `${c[0]},${c[1]}`;
  /** Walk along cell centres to `target` within room i, around the blocks. */
  function* walkCells(i: number, target: Cell): Ctl {
    const here = cellOf(w.player.x, w.player.z);
    yield* walkTo(w, ...cellCentre(here));
    const free = roomCells(i);
    const blocked = new Set(w.blocks.map((b) => k(b.cell)));
    const prev = new Map<string, Cell | null>([[k(here), null]]);
    const todo: Cell[] = [here];
    while (todo.length) {
      const c = todo.shift()!;
      if (sameCell(c, target)) break;
      for (const [dc, dr] of DIRS) {
        const n: Cell = [c[0] + dc, c[1] + dr];
        const nk = n[1] * 5 + n[0];
        if (n[0] < 0 || n[0] > 4 || !free.has(nk) || blocked.has(k(n)) || prev.has(k(n))) continue;
        prev.set(k(n), c);
        todo.push(n);
      }
    }
    if (!prev.has(k(target))) throw new Error(`no path to ${k(target)}`);
    const path: Cell[] = [];
    for (let c: Cell | null = target; c && !sameCell(c, here); c = prev.get(k(c)) ?? null) path.unshift(c);
    for (const c of path) yield* walkTo(w, ...cellCentre(c));
  }
  for (let i = 0; i < ROOMS; i++) {
    if (i > 0) {
      yield* walkCells(i - 1, EXIT[i - 1]);
      yield* walkTo(w, ...cellCentre([DOOR_COL, DOOR_ROW[i - 1]]));
      yield* walkTo(w, ...cellCentre(ENTRY[i]));
    }
    const blocks = w.blocks.filter((b) => b.room === i);
    const pushes = solveRoom(i, blocks.map((b) => b.cell), w.plates[i], cellOf(w.player.x, w.player.z))!;
    for (const push of pushes) {
      const behind: Cell = [push.cell[0] - push.dir[0], push.cell[1] - push.dir[1]];
      yield* walkCells(i, behind);
      const b = blocks.find((x) => sameCell(x.cell, push.cell))!;
      const [tx, tz] = cellCentre(push.cell);
      yield* walkUntil(w, tx, tz, () => !sameCell(b.cell, push.cell));
      yield* waitFor(() => !w.sliding(b));
    }
    const t = w.tick;
    yield* waitFor(() => w.tick > t + P4_OPEN);
  }
  yield* walkCells(ROOMS - 1, EXIT[ROOMS - 1]);
  yield* walkTo(w, ...cellCentre([DOOR_COL, DOOR_ROW[ROOMS - 1]]));
  yield* walkTo(w, ...mid(P4_FIELD));
}

function* p5(w: PortalsWorld): Ctl {
  while (w.room !== GOAL_ROOM) {
    const portal = w.portals.find((q) => q.room === w.room && w.dist[q.to] === w.dist[w.room] - 1)!;
    const room = w.room;
    yield* walkTo(w, portal.x, -DEPTH + 0.7);
    yield* walkUntil(w, portal.x, -DEPTH - 0.6, () => w.room !== room);
  }
  yield* walkTo(w, ...mid(fieldRect(GOAL_ROOM)));
}

const CONTROLLERS: Record<string, (w: never) => Ctl> = {
  p1_doors: p1,
  p2_workshop: p2,
  p3_bridges: p3,
  p4_blocks: p4,
  p5_portals: p5,
};

/** Inputs per tick (index = tick - 1) that solve the task on this seed. */
export function solvePlanning(task: TaskSpec, seed: number): TickInput[] {
  const w = task.create(seed) as RoomWorld;
  const out: TickInput[] = [];
  for (const input of CONTROLLERS[task.id](w as never)) {
    w.step(input, w.tick + 1);
    out.push(input);
    if (w.outcome() === "success") break;
  }
  return out;
}
