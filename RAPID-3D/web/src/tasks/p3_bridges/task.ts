// P3 Plates and bridges (docs/planning_tasks.md): four gaps lie in a row between the start and
// the green field, with three islands between them:
//
//   start | gap 1 | island 1 | gap 2 | island 2 | gap 3 | island 3 | gap 4 | green field
//
// The gaps get longer: gap k (1..4) is k bridge tiles long, each tile 2.2 m, longer than a
// running jump (about 1.8 m), so a missing tile cannot be jumped over. A tile is either up (level
// with the floor) or sunk into the pit; all start down. The platform before gap k has k coloured
// plates in a row, and they act only on that gap. Stepping onto a plate flips the tiles it
// controls (down ones rise, up ones sink); the seed decides which. Exactly one set of plates
// raises the whole gap; with 2 or more plates it is never all of them, and with 3 or more never a
// single plate. So gap 1 shows what a plate does, gap 2 has a decoy, and gaps 3 and 4 need the
// right combination. Stepping on a plate again undoes it, so nothing can get stuck. Falling into
// a pit counts as a hit and puts the player back on the last platform it stood on (movement keys
// ignored for 0.5 s); the tiles stay as they are.
//
// Milestones: 1-3 = standing on island 1, 2, 3 for the first time; 4 = on the green field after
// gap 4. Each milestone is one more gap closed, and each gap is harder than the one before.

import * as THREE from "three";
import { Rng } from "../../platform/rng.ts";
import {
  COLORS, GO_GREEN, ITEM_COLORS, type ItemColor, type Rect, RoomWorld, WALL, boxOver, buildRoom, floorPatch, inside,
  planningTask, rect, square,
} from "../common/rooms.ts";

export const HALF_WIDTH = 3;
export const GAPS = 4;
/** Length of one bridge tile; gap k (0..3) has k + 1 tiles. */
export const TILE = 2.2;
export const START_DEPTH = 4;
export const ISLAND = 2.5;
export const END_DEPTH = 3;
export const PIECE_HALF = 0.8;
export const PIT_DEPTH = 1.5;
export const DOWN_Y = -1.2;
export const MOVE_TICKS = 20;
/** Plates lie in a row 1.1 m before the gap they act on, off the walkway in the middle. */
export const PLATE = { size: 0.7, before: 1.1, slots: [-2.4, -1.4, 1.4, 2.4] };
const PLATE_COLORS: ItemColor[] = ["blue", "yellow", "purple", "cyan"];

export const tiles = (k: number): number => k + 1;
export const gapLength = (k: number): number => tiles(k) * TILE;
/** z where gap k (0..3) starts (near edge) and ends (far edge). */
export function gapStart(k: number): number {
  let z = -START_DEPTH;
  for (let j = 0; j < k; j++) z -= gapLength(j) + ISLAND;
  return z;
}
export const gapEnd = (k: number): number => gapStart(k) - gapLength(k);
/** Platform k: 0 = start, 1-3 = islands, 4 = the end with the green field. */
export function platformRect(k: number): Rect {
  if (k === 0) return rect(-HALF_WIDTH, HALF_WIDTH, gapStart(0), 0);
  const near = gapEnd(k - 1);
  return rect(-HALF_WIDTH, HALF_WIDTH, near - (k === GAPS ? END_DEPTH : ISLAND), near);
}
export const platformMid = (k: number): number => (platformRect(k).z0 + platformRect(k).z1) / 2;
/** z of the plate row on platform k (0..3). */
export const plateRow = (k: number): number => gapStart(k) + PLATE.before;
export const END_Z = platformRect(GAPS).z0;
export const ROOM: Rect = rect(-HALF_WIDTH, HALF_WIDTH, END_Z, 0);
export const FIELD: Rect = rect(-0.8, 0.8, END_Z + 0.6, END_Z + 2.2);
/** Tile j of gap k (j = 0 nearest). */
export const tileRect = (k: number, j: number): Rect => rect(-PIECE_HALF, PIECE_HALF, gapStart(k) - (j + 1) * TILE, gapStart(k) - j * TILE);

export interface Plate {
  id: string;
  /** The platform it lies on (0..3); it acts on the gap right after it. */
  platform: number;
  rect: Rect;
  color: ItemColor;
  /** Bit j: the plate flips tile j of its gap. */
  mask: number;
}

/** Every set of plates (as indices into masks) that raises all n tiles from all down. */
export function gapSolutions(masks: number[], n: number): number[][] {
  const out: number[][] = [];
  for (let set = 0; set < 1 << masks.length; set++) {
    let up = 0;
    masks.forEach((m, i) => { if (set & (1 << i)) up ^= m; });
    if (up === (1 << n) - 1) out.push(masks.map((_, i) => i).filter((i) => set & (1 << i)));
  }
  return out;
}

/** The layout rule in the header, for the n masks of one gap with n tiles. */
export function goodGap(masks: number[], n: number): boolean {
  const sols = gapSolutions(masks, n);
  if (sols.length !== 1) return false;
  const size = sols[0].length;
  return (n < 2 || size < n) && (n < 3 || size > 1);
}

export class BridgesWorld extends RoomWorld {
  readonly plates: Plate[] = [];
  /** up[k] bit j: tile j of gap k is up. */
  readonly up: number[] = Array(GAPS).fill(0);
  /** The platform the player last stood on. */
  platform = 0;
  private movedAt: number[][] = Array.from({ length: GAPS }, (_, k) => Array(tiles(k)).fill(-1e9));
  private readonly meshes: THREE.Mesh[][] = [];
  private onPlate = new Set<string>();

  constructor(seed: number) {
    super({ x: 0, z: -1, yaw: 0 });
    const rng = new Rng(seed);
    const s = this.scene;
    buildRoom(s, ROOM, [], null).forEach((w, i) => this.solids.set(`wall${i}`, w));
    for (let k = 0; k <= GAPS; k++) s.add(floorPatch(platformRect(k), COLORS.floor, 0));
    for (let k = 0; k < GAPS; k++) {
      s.add(floorPatch(rect(-HALF_WIDTH, HALF_WIDTH, gapEnd(k), gapStart(k)), "#495057", -PIT_DEPTH));
      for (const z of [gapStart(k), gapEnd(k)]) {
        const face = new THREE.Mesh(new THREE.PlaneGeometry(2 * HALF_WIDTH, PIT_DEPTH), new THREE.MeshLambertMaterial({ color: "#868e96", side: THREE.DoubleSide }));
        face.position.set(0, -PIT_DEPTH / 2, z);
        s.add(face);
      }
      for (const x of [-HALF_WIDTH - WALL / 2, HALF_WIDTH + WALL / 2]) s.add(boxOver(rect(x - WALL / 2, x + WALL / 2, gapEnd(k), gapStart(k)), -PIT_DEPTH, 0, "#868e96", false));
    }
    s.add(floorPatch(FIELD, COLORS.goal, 0.002));

    // what the plates do (see the header)
    for (let k = 0; k < GAPS; k++) {
      const n = tiles(k);
      let masks: number[];
      do masks = Array.from({ length: n }, () => rng.int(1, (1 << n) - 1));
      while (!goodGap(masks, n));
      const slots = (n === 1 ? [rng.pick([-1.4, 1.4])] : rng.shuffle(PLATE.slots).slice(0, n)).sort((a, b) => a - b);
      const colors = rng.shuffle(PLATE_COLORS);
      masks.forEach((mask, i) => {
        this.plates.push({ id: `plate${k}_${i}`, platform: k, rect: square(slots[i], plateRow(k), PLATE.size), color: colors[i], mask });
      });
    }
    for (const pl of this.plates) s.add(boxOver(pl.rect, 0, 0.03, ITEM_COLORS[pl.color]));
    for (let k = 0; k < GAPS; k++) {
      this.meshes.push([]);
      for (let j = 0; j < tiles(k); j++) {
        const r = tileRect(k, j);
        const m = boxOver(rect(r.x0, r.x1, r.z0 + 0.03, r.z1 - 0.03), -0.3, 0, "#adb5bd");
        this.meshes[k].push(m);
        s.add(m);
      }
    }
    this.renderTiles(0);
  }

  isUp(k: number, j: number): boolean {
    return (this.up[k] & (1 << j)) !== 0;
  }

  /** Is the whole of gap k bridged? */
  closed(k: number): boolean {
    return this.up[k] === (1 << tiles(k)) - 1;
  }

  groundAt(x: number, z: number): number {
    for (let k = 0; k < GAPS; k++) {
      if (z > gapStart(k) || z < gapEnd(k)) continue;
      const j = Math.min(tiles(k) - 1, Math.floor((gapStart(k) - z) / TILE));
      return this.isUp(k, j) && Math.abs(x) <= PIECE_HALF ? 0 : -3;
    }
    return 0;
  }

  protected update(t: number): void {
    this.renderTiles(t);
  }

  private renderTiles(t: number): void {
    for (let k = 0; k < GAPS; k++) {
      for (let j = 0; j < tiles(k); j++) {
        const f = Math.min(1, (t - this.movedAt[k][j]) / MOVE_TICKS);
        const to = this.isUp(k, j) ? 0 : DOWN_Y;
        const from = this.isUp(k, j) ? DOWN_Y : 0;
        this.meshes[k][j].position.y = from + (to - from) * f - 0.15;
      }
    }
  }

  protected afterMove(t: number): void {
    const p = this.player;
    if (p.y < -0.5) {
      this.fall("pit", { x: 0, z: platformMid(this.platform), yaw: 0 }, { platform: this.platform });
      return;
    }
    for (let k = 0; k <= GAPS; k++) if (p.grounded && inside(platformRect(k), p.x, p.z)) this.platform = k;
    const now = new Set<string>();
    for (const pl of this.plates) if (p.grounded && inside(pl.rect, p.x, p.z)) now.add(pl.id);
    for (const pl of this.plates) {
      if (!now.has(pl.id) || this.onPlate.has(pl.id)) continue;
      this.up[pl.platform] ^= pl.mask;
      for (let j = 0; j < tiles(pl.platform); j++) if (pl.mask & (1 << j)) this.movedAt[pl.platform][j] = t;
    }
    this.onPlate = now;
    for (let k = 1; k < GAPS; k++) if (this.standsOn(platformRect(k))) this.reach(k);
    if (!this.done && this.standsOn(FIELD)) this.succeed();
  }

  protected taskState(): Record<string, unknown> {
    return {
      up: this.up.map((u, k) => Array.from({ length: tiles(k) }, (_, j) => (u & (1 << j)) !== 0)),
      platform: this.platform,
      plates: this.plates.map((pl) => ({ platform: pl.platform, color: pl.color, tiles: Array.from({ length: tiles(pl.platform) }, (_, j) => j).filter((j) => pl.mask & (1 << j)).map((j) => j + 1) })),
    };
  }
}

export default planningTask({
  id: "p3_bridges",
  title: "P3 Plates and bridges",
  sentence: GO_GREEN,
  description: "Planning. Pits with sunken bridge tiles lie between islands on the way to the green field, and coloured plates lie on the floor.",
  create: (seed) => new BridgesWorld(seed),
});
