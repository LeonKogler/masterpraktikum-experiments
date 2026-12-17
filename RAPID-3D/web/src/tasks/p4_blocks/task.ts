// P4 Push blocks (docs/planning_tasks.md): three rooms on a grid of 1 m cells, each closed by a
// grey door, then the green field. Wooden blocks can be pushed by walking into them: a block moves
// one cell away from the player (in 0.25 s) if the cell behind it is free, so walking on keeps
// pushing it. Blocks cannot be pulled. Dark plates lie on the floor; a door opens for good once
// blocks stand on all plates of its room (rooms 1 and 2: one block, one plate; room 3: two blocks,
// two plates). A white tile with a black ring in each room puts that room's blocks back where they
// started, so a block pushed into a corner never makes the task unsolvable. The seed places
// blocks and plates; every layout is checked to be solvable (room 1: 2-6 pushes, room 2: 4-10,
// room 3: 4-14).
//
// Milestones: 1 = door 1 opens; 2 = door 2 opens; 3 = a block on a plate in room 3; 4 = on the
// green field, right behind door 3, so milestone 4 stands for opening door 3.

import * as THREE from "three";
import { Rng } from "../../platform/rng.ts";
import {
  COLORS, GO_GREEN, type Rect, RoomWorld, WALL_HEIGHT, boxOver, buildRoom, circleHits, floorPatch, inside, planningTask,
  RADIUS, rect, square, TOUCH,
} from "../common/rooms.ts";

export const COLS = 5;
/** Rows of the rooms (row r is 1 m deep, its middle at z = -(r + 0.5)); rows 4, 9 and 14 are
 *  walls with a door in column 2; rows 15-16 hold the green field. */
export const ROOM_ROWS = [[0, 1, 2, 3], [5, 6, 7, 8], [10, 11, 12, 13]];
export const DOOR_COL = 2;
export const DOOR_ROW = [4, 9, 14];
export const ROOMS = 3;
export const ENTRY: Cell[] = [[2, 0], [2, 5], [2, 10]];
export const EXIT: Cell[] = [[2, 3], [2, 8], [2, 13]];
export const RESET: Cell[] = [[0, 0], [0, 5], [0, 10]];
export const FIELD: Rect = rect(-1, 1, -16.8, -15.3);
export const BLOCK = 0.9;
export const SLIDE_TICKS = 15;
export const OPEN_TICKS = 30;
/** Blocks (= plates) per room, and the fewest and most pushes a layout may need. */
const BLOCKS = [1, 1, 2];
const PUSHES = [[2, 6], [4, 10], [4, 14]];

export type Cell = [number, number];
export const cellCentre = ([c, r]: Cell): [number, number] => [c - 2, -(r + 0.5)];
export const cellOf = (x: number, z: number): Cell => [Math.floor(x + 2.5), Math.floor(-z)];
export const sameCell = (a: Cell, b: Cell): boolean => a[0] === b[0] && a[1] === b[1];
export const cellRect = (cell: Cell, size = 1): Rect => square(...cellCentre(cell), size);
export const DIRS: Cell[] = [[1, 0], [-1, 0], [0, 1], [0, -1]];

// ---- search over pushes ----------------------------------------------------------------------
export interface Push {
  /** The block's cell before the push and the direction (row +1 = away from the start). */
  cell: Cell;
  dir: Cell;
}

const key = ([c, r]: Cell) => r * COLS + c;
const unkey = (k: number): Cell => [k % COLS, Math.floor(k / COLS)];

/** Cells of room i that blocks may use (all but the reset tile). */
export function roomCells(i: number): Set<number> {
  const out = new Set<number>();
  for (const r of ROOM_ROWS[i]) for (let c = 0; c < COLS; c++) out.add(key([c, r]));
  out.delete(key(RESET[i]));
  return out;
}

function flood(free: Set<number>, blocks: Set<number>, from: number): Set<number> {
  const seen = new Set([from]);
  const todo = [from];
  while (todo.length) {
    const [c, r] = unkey(todo.pop()!);
    for (const [dc, dr] of DIRS) {
      const n = key([c + dc, r + dr]);
      if (c + dc < 0 || c + dc >= COLS || !free.has(n) || blocks.has(n) || seen.has(n)) continue;
      seen.add(n);
      todo.push(n);
    }
  }
  return seen;
}

/** Shortest pushes that put blocks on all plates of room i and leave its exit reachable, or
 *  null. The player walks on room cells only (never on the reset tile). */
export function solveRoom(i: number, blocks: Cell[], plates: Cell[], player: Cell, maxPushes = 30): Push[] | null {
  const free = roomCells(i);
  const exit = key(EXIT[i]);
  const plateKeys = plates.map(key);
  const startBlocks = blocks.map(key).sort((a, b) => a - b);
  const norm = (bs: number[], p: number) => Math.min(...flood(free, new Set(bs), p));
  const id = (bs: number[], p: number) => `${bs.join(",")}|${norm(bs, p)}`;
  const prev = new Map<string, { from: string; push: Push; bs: number[]; p: number } | null>();
  const first = id(startBlocks, key(player));
  prev.set(first, null);
  let layer: { bs: number[]; p: number; id: string }[] = [{ bs: startBlocks, p: key(player), id: first }];
  for (let depth = 0; depth <= maxPushes && layer.length; depth++) {
    const next: typeof layer = [];
    for (const st of layer) {
      const set = new Set(st.bs);
      const reach = flood(free, set, st.p);
      if (plateKeys.every((k) => set.has(k)) && reach.has(exit)) {
        const out: Push[] = [];
        for (let cur = st.id; prev.get(cur); cur = prev.get(cur)!.from) out.unshift(prev.get(cur)!.push);
        return out;
      }
      for (const b of st.bs) {
        const [c, r] = unkey(b);
        for (const [dc, dr] of DIRS) {
          const behind: Cell = [c - dc, r - dr], to: Cell = [c + dc, r + dr];
          if (to[0] < 0 || to[0] >= COLS || behind[0] < 0 || behind[0] >= COLS) continue;
          if (!reach.has(key(behind)) || !free.has(key(to)) || set.has(key(to))) continue;
          const bs = st.bs.map((x) => (x === b ? key(to) : x)).sort((x, y) => x - y);
          const nid = id(bs, b);
          if (prev.has(nid)) continue;
          prev.set(nid, { from: st.id, push: { cell: [c, r], dir: [dc, dr] }, bs, p: b });
          next.push({ bs, p: b, id: nid });
        }
      }
    }
    layer = next;
  }
  return null;
}

// ---- the world -------------------------------------------------------------------------------
export interface Block {
  id: string;
  room: number;
  start: Cell;
  cell: Cell;
  from: Cell;
  since: number;
  mesh: THREE.Mesh;
}

export class BlocksWorld extends RoomWorld {
  readonly blocks: Block[] = [];
  readonly plates: Cell[][];
  readonly openedAt: (number | null)[] = Array(ROOMS).fill(null);
  private readonly doors: THREE.Mesh[] = [];
  private onReset: boolean[] = Array(ROOMS).fill(false);

  constructor(seed: number) {
    super({ x: 0, z: -0.5, yaw: 0 });
    const rng = new Rng(seed);
    const s = this.scene;
    buildRoom(s, rect(-2.5, 2.5, -17, 0)).forEach((w, i) => this.solids.set(`wall${i}`, w));
    DOOR_ROW.forEach((row, i) => {
      for (const [x0, x1] of [[-2.5, -0.5], [0.5, 2.5]]) {
        const w = rect(x0, x1, -(row + 1), -row);
        this.solids.set(`row${row}${x0 < 0 ? "w" : "e"}`, w);
        s.add(boxOver(w, 0, WALL_HEIGHT, COLORS.wall));
      }
      const d = rect(-0.5, 0.5, -(row + 0.6), -(row + 0.4));
      this.solids.set(`door${i + 1}`, d);
      const m = boxOver(d, 0, WALL_HEIGHT, COLORS.door);
      this.doors.push(m);
      s.add(m);
    });
    s.add(floorPatch(FIELD, COLORS.goal, 0.002));

    this.plates = [];
    BLOCKS.forEach((n, i) => {
      const cells = [...roomCells(i)].map(unkey).filter((c) => !sameCell(c, ENTRY[i]));
      for (;;) {
        const pick = rng.shuffle(cells);
        const blocks = pick.slice(0, n);
        const plates = pick.slice(n, 2 * n);
        if (plates.some((p) => sameCell(p, EXIT[i]))) continue;
        const sol = solveRoom(i, blocks, plates, ENTRY[i], PUSHES[i][1]);
        if (!sol || sol.length < PUSHES[i][0]) continue;
        this.plates.push(plates);
        blocks.forEach((b, j) => {
          const mesh = boxOver(square(0, 0, BLOCK), 0, BLOCK, "#b08968");
          s.add(mesh);
          this.blocks.push({ id: `block${i + 1}${j}`, room: i, start: b, cell: b, from: b, since: -1e9, mesh });
        });
        break;
      }
    });
    for (const plates of this.plates) for (const p of plates) s.add(boxOver(cellRect(p, 0.8), 0, 0.02, "#495057"));
    for (const c of RESET) {
      s.add(floorPatch(cellRect(c, 0.8), "#f8f9fa", 0.003));
      const ring = new THREE.Mesh(new THREE.TorusGeometry(0.25, 0.04, 8, 32), new THREE.MeshLambertMaterial({ color: COLORS.dark }));
      ring.rotation.x = -Math.PI / 2;
      const [x, z] = cellCentre(c);
      ring.position.set(x, 0.01, z);
      s.add(ring);
    }
    this.update(0);
  }

  /** Where a block is at tick t (it slides from `from` to `cell`). */
  blockPos(b: Block, t = this.tick): [number, number] {
    const f = Math.min(1, Math.max(0, (t - b.since) / SLIDE_TICKS));
    const [x0, z0] = cellCentre(b.from), [x1, z1] = cellCentre(b.cell);
    return [x0 + (x1 - x0) * f, z0 + (z1 - z0) * f];
  }

  sliding(b: Block, t = this.tick): boolean {
    return t - b.since < SLIDE_TICKS;
  }

  isOpen(k: number): boolean {
    return this.openedAt[k - 1] !== null;
  }

  covered(i: number): boolean[] {
    return this.plates[i].map((p) => this.blocks.some((b) => b.room === i && !this.sliding(b) && sameCell(b.cell, p)));
  }

  protected update(t: number): void {
    for (const b of this.blocks) {
      const [x, z] = this.blockPos(b, t);
      b.mesh.position.set(x, BLOCK / 2, z);
      this.solids.set(b.id, square(x, z, BLOCK));
    }
    for (let k = 1; k <= ROOMS; k++) {
      const o = this.openedAt[k - 1];
      if (o === null) continue;
      const f = Math.min(1, (t - o) / OPEN_TICKS);
      this.doors[k - 1].position.y = WALL_HEIGHT / 2 - f * (WALL_HEIGHT - 0.02);
      if (f >= 1) this.solids.delete(`door${k}`);
    }
  }

  protected afterMove(t: number, moving: [number, number] | null): void {
    const p = this.player;
    if (moving) this.push(t, moving);
    // reset tiles
    RESET.forEach((c, i) => {
      const on = p.grounded && inside(cellRect(c, 0.8), p.x, p.z);
      if (on && !this.onReset[i]) {
        for (const b of this.blocks) if (b.room === i) {
          b.cell = b.start;
          b.from = b.start;
          b.since = -1e9;
        }
      }
      this.onReset[i] = on;
    });
    for (let i = 0; i < ROOMS; i++) {
      const c = this.covered(i);
      // a room counts once the door before it is open
      if (i > 0 && !this.isOpen(i)) break;
      if (i === 2 && c.some(Boolean)) this.reach(3);
      if (!this.isOpen(i + 1) && c.every(Boolean)) {
        this.openedAt[i] = t;
        if (i < 2) this.reach(i + 1);
      }
    }
    if (!this.done && this.standsOn(FIELD)) this.succeed();
  }

  /** Walking into a block pushes it one cell along the side the player is on. */
  private push(t: number, [mx, mz]: [number, number]): void {
    const p = this.player;
    for (const b of this.blocks) {
      if (this.sliding(b, t)) continue;
      const [bx, bz] = this.blockPos(b, t);
      if (!circleHits(p.x, p.z, RADIUS + TOUCH, square(bx, bz, BLOCK))) continue;
      const dx = bx - p.x, dz = bz - p.z;
      const alongX = Math.abs(dx) > Math.abs(dz);
      if ((alongX ? Math.abs(dz) : Math.abs(dx)) > 0.45) continue;
      const wx = alongX ? Math.sign(dx) : 0, wz = alongX ? 0 : Math.sign(dz);
      if (mx * wx + mz * wz < 0.7) continue;
      const to: Cell = [b.cell[0] + wx, b.cell[1] - wz];
      const free = roomCells(b.room);
      if (to[0] < 0 || to[0] >= COLS || !free.has(key(to))) continue;
      if (this.blocks.some((o) => o !== b && sameCell(o.cell, to))) continue;
      if (circleHits(p.x, p.z, RADIUS, cellRect(to, BLOCK))) continue;
      b.from = b.cell;
      b.cell = to;
      b.since = t;
      return;
    }
  }

  protected taskState(): Record<string, unknown> {
    return {
      blocks: this.blocks.map((b) => ({ id: b.id, cell: b.cell, sliding: this.sliding(b) })),
      plates: this.plates,
      doors_open: this.openedAt.map((o) => o !== null),
    };
  }
}

export default planningTask({
  id: "p4_blocks",
  title: "P4 Push blocks",
  sentence: GO_GREEN,
  description: "Planning. Three rooms with doors, wooden blocks and dark plates on the floor.",
  create: (seed) => new BlocksWorld(seed),
});
