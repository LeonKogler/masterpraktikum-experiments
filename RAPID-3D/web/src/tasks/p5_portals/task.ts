// P5 Portals (docs/planning_tasks.md): six closed rooms that look alike except for the colour of
// the floor. In the far wall of each room are two dark openings, the portals, each marked with an
// object above it. Walking into a portal puts the player into another room, at its back, facing
// that room's portals. Where each portal leads comes from the seed; the marks say nothing about
// it. One room holds the green field (and one portal, back into another room). From the start
// the green room is four portals away at best, and several portals lead back or sideways, so
// the player has to remember where the portals it tried led.
//
// Milestones: 1-3 = first time in a room that is 3, 2, 1 portals from the green room; 4 = on the
// green field, so milestone 4 stands for finding the last portal.

import * as THREE from "three";
import { Rng } from "../../platform/rng.ts";
import {
  COLORS, GO_GREEN, type Item, type ItemColor, type Rect, RoomWorld, SHAPES, START_PITCH, WALL_HEIGHT, boxOver, buildRoom,
  floorPatch, itemMesh, itemName, planningTask, rect, wallsAround,
} from "../common/rooms.ts";

export const ROOMS = 6;
export const START_DISTANCE = 4;
export const GOAL_ROOM = ROOMS - 1;
export const SPACING = 20;
export const HALF_WIDTH = 3;
export const DEPTH = 6;
export const PORTAL = { width: 1.2, depth: 0.8, height: 2.0, offset: 1.5 };
export const ARRIVAL_Z = -1.2;
const FLOORS = ["#d0ebff", "#fff3bf", "#e5dbff", "#c3fae8", "#ffe8cc", "#dee2e6"];
const MARK_COLORS: ItemColor[] = ["blue", "yellow", "purple", "cyan", "black"];

export const roomX = (i: number): number => i * SPACING;
export const roomRect = (i: number): Rect => rect(roomX(i) - HALF_WIDTH, roomX(i) + HALF_WIDTH, -DEPTH, 0);
export const fieldRect = (i: number): Rect => rect(roomX(i) + 0.6, roomX(i) + 1.8, -4.0, -2.8);

export interface Portal {
  room: number;
  /** x of its middle */
  x: number;
  to: number;
  mark: Item;
}

/** Portals needed from each room to the green room (Infinity if it cannot be reached). */
export function distances(portals: Portal[]): number[] {
  const d = Array(ROOMS).fill(Infinity);
  d[GOAL_ROOM] = 0;
  for (let changed = true; changed;) {
    changed = false;
    for (const p of portals) if (d[p.to] + 1 < d[p.room]) {
      d[p.room] = d[p.to] + 1;
      changed = true;
    }
  }
  return d;
}

export class PortalsWorld extends RoomWorld {
  readonly portals: Portal[];
  readonly dist: number[];
  room = 0;
  teleports = 0;

  constructor(seed: number) {
    super({ x: roomX(0), z: ARRIVAL_Z, yaw: 0 });
    const rng = new Rng(seed);
    const s = this.scene;
    // where the portals lead: the green room exactly 3 portals from the start
    let targets: number[][] = [];
    for (;;) {
      targets = [];
      for (let i = 0; i < GOAL_ROOM; i++) {
        const rooms = Array.from({ length: ROOMS }, (_, r) => r);
        const a = rng.pick(rooms.filter((r) => r !== i));
        const b = rng.pick(rooms.filter((r) => r !== i && r !== a));
        targets.push([a, b]);
      }
      targets.push([rng.int(0, GOAL_ROOM - 1)]);
      const trial: Portal[] = targets.flatMap((ts, room) => ts.map((to) => ({ room, x: 0, to, mark: { shape: "cube", color: "blue" } as Item })));
      if (distances(trial)[0] === START_DISTANCE) break;
    }
    const marks = rng.shuffle(SHAPES.flatMap((shape) => MARK_COLORS.map((color) => ({ shape, color }))));
    const floors = rng.shuffle(FLOORS);
    this.portals = [];
    for (let i = 0; i < ROOMS; i++) {
      const cx = roomX(i);
      const xs = i === GOAL_ROOM ? [cx - PORTAL.offset] : [cx - PORTAL.offset, cx + PORTAL.offset];
      const walls = buildRoom(s, roomRect(i), xs.map((x): ["n", number, number] => ["n", x, PORTAL.width]), floors[i]);
      walls.forEach((w, j) => this.solids.set(`wall${i}_${j}`, w));
      xs.forEach((x, j) => {
        const niche = rect(x - PORTAL.width / 2, x + PORTAL.width / 2, -DEPTH - PORTAL.depth, -DEPTH);
        wallsAround(niche, [["s", x, PORTAL.width]]).forEach((w, k) => {
          this.solids.set(`niche${i}_${j}_${k}`, w);
          s.add(boxOver(w, 0, WALL_HEIGHT, COLORS.wall));
        });
        s.add(floorPatch(niche, "#212529", 0.001));
        const back = new THREE.Mesh(new THREE.PlaneGeometry(PORTAL.width, PORTAL.height), new THREE.MeshLambertMaterial({ color: "#212529" }));
        back.position.set(x, PORTAL.height / 2, niche.z0 + 0.01);
        s.add(back);
        s.add(boxOver(rect(niche.x0, niche.x1, niche.z0, niche.z1), PORTAL.height, WALL_HEIGHT, COLORS.wall));
        const mark = marks[this.portals.length];
        const m = itemMesh(mark, 0.35);
        m.position.set(x, PORTAL.height + 0.1, -DEPTH + 0.25);
        s.add(m);
        this.portals.push({ room: i, x, to: targets[i][j], mark });
      });
    }
    s.add(floorPatch(fieldRect(GOAL_ROOM), COLORS.goal, 0.002));
    this.dist = distances(this.portals);
  }

  protected afterMove(): void {
    const p = this.player;
    if (p.z < -DEPTH - 0.05) {
      const portal = this.portals.find((q) => q.room === this.room && Math.abs(p.x - q.x) < PORTAL.width / 2 + 0.01);
      if (portal) {
        this.room = portal.to;
        this.teleports += 1;
        p.x = roomX(portal.to);
        p.z = ARRIVAL_Z;
        p.yaw = 0;
        p.pitch = START_PITCH;
        const d = this.dist[this.room];
        if (d >= 1 && d < START_DISTANCE) this.reach(START_DISTANCE - d);
      }
    }
    if (!this.done && this.room === GOAL_ROOM && this.standsOn(fieldRect(GOAL_ROOM))) this.succeed();
  }

  protected taskState(): Record<string, unknown> {
    return {
      room: this.room,
      teleports: this.teleports,
      portals: this.portals.map((q) => ({ room: q.room, mark: itemName(q.mark), to: q.to })),
    };
  }
}

export default planningTask({
  id: "p5_portals",
  title: "P5 Portals",
  sentence: GO_GREEN,
  description: "Planning. Look-alike rooms with dark openings in the far wall. Find the way to the room with the green field.",
  create: (seed) => new PortalsWorld(seed),
});
