// P1 Token doors (docs/planning_tasks.md): four rooms in a row, each closed by a grey door,
// then the room with the green field. Tokens (small objects of different shapes and colours)
// stand on pedestals along the side walls. Walking into a pedestal takes its token; if the player
// already carries one, the two are swapped. Walking into a door with the right token opens it
// (the token is used up); with any other token, or none, the door only shakes. Nothing on a
// door or a token says which token opens it: the seed decides.
//
// Each door is a little harder than the one before:
// - room 1: 2 tokens, one opens door 1;
// - room 2: 3 tokens, one opens door 2, two open nothing;
// - room 3: 3 tokens, one opens door 3, one opens door 4, one opens nothing;
// - room 4: 2 tokens that open nothing, so the key to door 4 has to be fetched from room 3.
// Milestones: doors 1, 2, 3 open; 4 = standing on the green field (success), which lies right
// behind door 4, so milestone 4 stands for opening door 4.

import type * as THREE from "three";
import { Rng } from "../../platform/rng.ts";
import {
  COLORS, GO_GREEN, type Item, type ItemColor, type Rect, RoomWorld, SHAPES, WALL_HEIGHT, boxOver, buildRoom, floorPatch,
  itemMesh, itemName, planningTask, rect, sameItem, square,
} from "../common/rooms.ts";

export const ROOM_DEPTH = 5;
export const HALF_WIDTH = 3;
export const DOOR_WIDTH = 1.4;
export const DOORS = 4;
/** z of the wall in front of door k (1..4). */
export const doorZ = (k: number): number => -ROOM_DEPTH * k;
/** z of the middle of room k (1..4; 5 = the goal room). */
export const roomMid = (k: number): number => -ROOM_DEPTH * k + ROOM_DEPTH / 2;
export const END_Z = -ROOM_DEPTH * DOORS - 3;
export const FIELD: Rect = rect(-1.5, 1.5, END_Z + 0.4, END_Z + 2.4);
export const PEDESTAL = { size: 0.5, height: 0.9 };
export const OPEN_TICKS = 30;
export const SHAKE_TICKS = 20;
const TOKEN_COLORS: ItemColor[] = ["blue", "yellow", "purple", "cyan", "black"];

export interface Pedestal {
  id: string;
  room: number;
  x: number;
  z: number;
  rect: Rect;
  item: Item | null;
  mesh: THREE.Object3D | null;
}

export class DoorsWorld extends RoomWorld {
  readonly pedestals: Pedestal[] = [];
  /** The token that opens door k, at index k - 1. */
  readonly keys: Item[];
  /** Tick at which door k started to open (index k - 1), or null. */
  readonly openedAt: (number | null)[] = Array(DOORS).fill(null);
  private shakeFrom: number[] = Array(DOORS).fill(-1e9);
  private readonly doors: THREE.Mesh[] = [];

  constructor(seed: number) {
    super({ x: 0, z: -1, yaw: 0 });
    const rng = new Rng(seed);
    const s = this.scene;
    const hall = rect(-HALF_WIDTH, HALF_WIDTH, END_Z, 0);
    buildRoom(s, hall).forEach((w, i) => this.solids.set(`wall${i}`, w));
    for (let k = 1; k <= DOORS; k++) {
      const z = doorZ(k);
      for (const [x0, x1] of [[-HALF_WIDTH, -DOOR_WIDTH / 2], [DOOR_WIDTH / 2, HALF_WIDTH]]) {
        const w = rect(x0, x1, z - 0.1, z + 0.1);
        this.solids.set(`cross${k}${x0 < 0 ? "w" : "e"}`, w);
        s.add(boxOver(w, 0, WALL_HEIGHT, COLORS.wall));
      }
      const d = rect(-DOOR_WIDTH / 2, DOOR_WIDTH / 2, z - 0.08, z + 0.08);
      this.solids.set(`door${k}`, d);
      const m = boxOver(d, 0, WALL_HEIGHT, COLORS.door);
      this.doors.push(m);
      s.add(m);
    }
    s.add(floorPatch(FIELD, COLORS.goal, 0.002));

    // tokens: all different; which opens which door comes from the seed
    const pool = rng.shuffle(SHAPES.flatMap((shape) => TOKEN_COLORS.map((color) => ({ shape, color }))));
    const [key1, key2, key3, key4, ...decoys] = pool;
    this.keys = [key1, key2, key3, key4];
    const content: Item[][] = [
      rng.shuffle([key1, decoys[0]]),
      rng.shuffle([key2, decoys[1], decoys[2]]),
      rng.shuffle([key3, key4, decoys[3]]),
      rng.shuffle([decoys[4], decoys[5]]),
    ];
    content.forEach((items, i) => {
      const room = i + 1;
      const mid = roomMid(room);
      const slots = rng.shuffle([[-2.4, mid + 1.2], [-2.4, mid - 1.2], [2.4, mid + 1.2], [2.4, mid - 1.2]]).slice(0, items.length);
      slots.forEach(([x, z], j) => {
        const p: Pedestal = { id: `pedestal${room}${j}`, room, x, z, rect: square(x, z, PEDESTAL.size), item: null, mesh: null };
        this.solids.set(p.id, p.rect);
        s.add(boxOver(p.rect, 0, PEDESTAL.height, COLORS.pedestal));
        this.pedestals.push(p);
        this.put(p, items[j]);
      });
    });
  }

  private put(p: Pedestal, item: Item | null): void {
    if (p.mesh) this.scene.remove(p.mesh);
    p.item = item;
    p.mesh = null;
    if (!item) return;
    const m = itemMesh(item, 0.3);
    m.position.set(p.x, PEDESTAL.height, p.z);
    this.scene.add(m);
    p.mesh = m;
  }

  isOpen(k: number): boolean {
    return this.openedAt[k - 1] !== null;
  }

  protected touchables(): Iterable<[string, Rect]> {
    const out: [string, Rect][] = this.pedestals.map((p) => [p.id, p.rect]);
    for (let k = 1; k <= DOORS; k++) if (!this.isOpen(k)) out.push([`door${k}`, this.solids.get(`door${k}`)!]);
    return out;
  }

  protected onTouch(id: string, t: number): void {
    const p = this.pedestals.find((q) => q.id === id);
    if (p) {
      if (!p.item && !this.carried) return;
      const take = p.item;
      this.put(p, this.carried);
      this.setCarried(take);
      return;
    }
    const k = Number(id.slice(4));
    if (sameItem(this.carried, this.keys[k - 1])) {
      this.setCarried(null);
      this.openedAt[k - 1] = t;
      if (k < DOORS) this.reach(k);
    } else {
      this.shakeFrom[k - 1] = t;
    }
  }

  protected update(t: number): void {
    for (let k = 1; k <= DOORS; k++) {
      const m = this.doors[k - 1];
      const o = this.openedAt[k - 1];
      if (o !== null) {
        const f = Math.min(1, (t - o) / OPEN_TICKS);
        m.position.y = WALL_HEIGHT / 2 - f * (WALL_HEIGHT - 0.02);
        if (f >= 1) this.solids.delete(`door${k}`);
      }
      const sh = t - this.shakeFrom[k - 1];
      m.position.x = sh >= 0 && sh < SHAKE_TICKS ? 0.04 * Math.sin(sh * 1.6) : 0;
    }
  }

  protected afterMove(): void {
    if (!this.done && this.standsOn(FIELD)) this.succeed();
  }

  protected taskState(): Record<string, unknown> {
    return {
      doors_open: this.openedAt.map((o) => o !== null),
      keys: this.keys.map(itemName),
      pedestals: Object.fromEntries(this.pedestals.map((p) => [p.id, itemName(p.item)])),
    };
  }
}

export default planningTask({
  id: "p1_doors",
  title: "P1 Token doors",
  sentence: GO_GREEN,
  description: "Planning. Four rooms closed by doors, with small objects on stands. Find out how to get through.",
  create: (seed) => new DoorsWorld(seed),
});
