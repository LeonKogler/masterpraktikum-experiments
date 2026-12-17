// Shared building blocks of the planning tasks (docs/planning_tasks.md): walled rooms on a flat
// floor, objects that react when the player starts touching them, an item the player carries
// (drawn in the lower right of the view, so the agent can see it), milestones and the green goal.
//
// Rules shared by all planning tasks:
// - The controls are those of the reflex tasks (w a s d, turning, space to jump). There is no
//   key to interact: the player touches things by walking into them (or onto them, for things
//   on the floor). An object reacts once when a touch starts; to use it again, step away first.
// - The player carries at most one item.
// - Nothing is red (red stays the colour of hazards, for the combined tasks). Green is the goal.
// - A wrong try only costs time: no task can get stuck.
// - 4 milestones, the 4th is success; the time limit is 180 s.
//
// Coordinates: x to the right, z towards the start (the player starts facing -z, yaw 0), metres.
// Walls and other solids are rectangles seen from above that block the player at any height.

import * as THREE from "three";
import { TICK_HZ } from "../../platform/constants.ts";
import { type TickInput } from "../../platform/input.ts";
import { Player } from "../../platform/player.ts";
import { type CameraPose, type TaskEvent, type TaskSpec, type TaskWorld } from "../../platform/task.ts";
import { KEYS } from "./course.ts";

export const TIME_LIMIT_S = 180;
export const MILESTONES = 4;
export const RADIUS = 0.3;
export const START_PITCH = -15;
export const WALL_HEIGHT = 3;
export const WALL = 0.2;
/** A touch counts within this distance of an object's side (the player stops up to one
 *  tick of walking, 0.033 m, before a solid). */
export const TOUCH = 0.06;
export const FREEZE_TICKS = Math.round(0.5 * TICK_HZ);

export const COLORS = {
  floor: "#e9ecef",
  wall: "#ffffff",
  line: "#5c636e",
  goal: "#2f9e44",
  door: "#868e96",
  machine: "#6c757d",
  pedestal: "#ced4da",
  dark: "#343a40",
};

/** Colours of items (never red or green). */
export const ITEM_COLORS = {
  white: "#f8f9fa",
  blue: "#1c7ed6",
  yellow: "#fcc419",
  purple: "#9c36b5",
  cyan: "#22b8cf",
  black: "#343a40",
} as const;
export type ItemColor = keyof typeof ITEM_COLORS;
export type Shape = "cube" | "sphere" | "cone" | "cylinder" | "ring" | "pyramid";
export const SHAPES: Shape[] = ["cube", "sphere", "cone", "cylinder", "ring", "pyramid"];
export interface Item {
  shape: Shape;
  color: ItemColor;
  /** A dark ball on top (P2). */
  top?: boolean;
  /** Standing on a dark round base (P2). */
  base?: boolean;
}
export const itemName = (i: Item | null): string | null =>
  i ? [i.color, i.shape, i.top ? "with a ball on top" : "", i.base ? "on a base" : ""].filter(Boolean).join(" ") : null;
export const sameItem = (a: Item | null, b: Item | null): boolean =>
  !!a && !!b && a.shape === b.shape && a.color === b.color && !!a.top === !!b.top && !!a.base === !!b.base;

export const r6 = (v: number): number => Math.round(v * 1e6) / 1e6 || 0;

// ---- rectangles ------------------------------------------------------------------------------
export interface Rect {
  x0: number;
  x1: number;
  z0: number;
  z1: number;
}

export const rect = (xa: number, xb: number, za: number, zb: number): Rect => ({ x0: Math.min(xa, xb), x1: Math.max(xa, xb), z0: Math.min(za, zb), z1: Math.max(za, zb) });
/** A square of side `size` around (x, z). */
export const square = (x: number, z: number, size: number): Rect => rect(x - size / 2, x + size / 2, z - size / 2, z + size / 2);
export const centre = (r: Rect): [number, number] => [(r.x0 + r.x1) / 2, (r.z0 + r.z1) / 2];
/** Is (x, z) inside the rectangle shrunk by m on every side? */
export const inside = (r: Rect, x: number, z: number, m = 0): boolean => x >= r.x0 + m && x <= r.x1 - m && z >= r.z0 + m && z <= r.z1 - m;
/** Does a circle overlap the rectangle? */
export function circleHits(x: number, z: number, r: number, R: Rect): boolean {
  const dx = Math.max(R.x0 - x, 0, x - R.x1);
  const dz = Math.max(R.z0 - z, 0, z - R.z1);
  return dx * dx + dz * dz < r * r;
}

/** Walls of thickness WALL just outside a room, with openings: [side, centre along the wall,
 *  width]. Sides: "n" (-z end), "s" (+z end), "w" (-x), "e" (+x). */
export function wallsAround(room: Rect, openings: [side: "n" | "s" | "w" | "e", at: number, width: number][] = []): Rect[] {
  const out: Rect[] = [];
  const t = WALL;
  const sides = {
    n: { a: room.x0 - t, b: room.x1 + t, make: (a: number, b: number) => rect(a, b, room.z0 - t, room.z0) },
    s: { a: room.x0 - t, b: room.x1 + t, make: (a: number, b: number) => rect(a, b, room.z1, room.z1 + t) },
    w: { a: room.z0, b: room.z1, make: (a: number, b: number) => rect(room.x0 - t, room.x0, a, b) },
    e: { a: room.z0, b: room.z1, make: (a: number, b: number) => rect(room.x1, room.x1 + t, a, b) },
  };
  for (const [side, def] of Object.entries(sides) as [keyof typeof sides, (typeof sides)["n"]][]) {
    const gaps = openings.filter((o) => o[0] === side).map(([, at, w]) => [at - w / 2, at + w / 2]).sort((p, q) => p[0] - q[0]);
    let from = def.a;
    for (const [g0, g1] of gaps) {
      if (g0 > from) out.push(def.make(from, g0));
      from = g1;
    }
    if (def.b > from) out.push(def.make(from, def.b));
  }
  return out;
}

// ---- meshes ----------------------------------------------------------------------------------
export const mat = (color: string) => new THREE.MeshLambertMaterial({ color });

/** Dark outline of a mesh's geometry, so edges stay visible against white. */
export function outline(m: THREE.Mesh, color = COLORS.line): THREE.Mesh {
  m.add(new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry), new THREE.LineBasicMaterial({ color })));
  return m;
}

/** A box over a rectangle, from height y0 to y1. */
export function boxOver(r: Rect, y0: number, y1: number, color: string, edges = true): THREE.Mesh {
  const m = new THREE.Mesh(new THREE.BoxGeometry(r.x1 - r.x0, y1 - y0, r.z1 - r.z0), mat(color));
  m.position.set((r.x0 + r.x1) / 2, (y0 + y1) / 2, (r.z0 + r.z1) / 2);
  return edges ? outline(m) : m;
}

/** A flat patch on the floor (or at height y). */
export function floorPatch(r: Rect, color: string, y = 0.001): THREE.Mesh {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(r.x1 - r.x0, r.z1 - r.z0), mat(color));
  m.rotation.x = -Math.PI / 2;
  m.position.set((r.x0 + r.x1) / 2, y, (r.z0 + r.z1) / 2);
  return m;
}

/** An item as a mesh of about `size` metres, its base at the origin. */
export function itemMesh(item: Item, size = 0.3): THREE.Group {
  const s = size;
  let g: THREE.BufferGeometry;
  let y = s / 2;
  /** height of the shape */
  let h = s;
  switch (item.shape) {
    case "cube": g = new THREE.BoxGeometry(s * 0.8, s * 0.8, s * 0.8); y = s * 0.4; h = s * 0.8; break;
    case "sphere": g = new THREE.SphereGeometry(s / 2, 24, 16); break;
    case "cone": g = new THREE.ConeGeometry(s / 2, s * 1.1, 24); y = s * 0.55; h = s * 1.1; break;
    case "cylinder": g = new THREE.CylinderGeometry(s * 0.38, s * 0.38, s, 24); break;
    case "ring": g = new THREE.TorusGeometry(s * 0.34, s * 0.13, 12, 32); y = s * 0.47; h = s * 0.94; break;
    case "pyramid": g = new THREE.ConeGeometry(s * 0.55, s, 4); break;
  }
  const m = new THREE.Mesh(g, mat(ITEM_COLORS[item.color]));
  m.position.y = y;
  if (item.shape === "cube" || item.shape === "pyramid") outline(m, COLORS.dark);
  const holder = new THREE.Group();
  holder.add(m);
  const lift = item.base ? s * 0.18 : 0;
  if (item.base) {
    const base = new THREE.Mesh(new THREE.CylinderGeometry(s * 0.62, s * 0.62, lift, 32), mat(COLORS.dark));
    base.position.y = lift / 2;
    holder.add(base);
    m.position.y += lift;
  }
  if (item.top) {
    const r = s * 0.16;
    const ball = new THREE.Mesh(new THREE.SphereGeometry(r, 20, 14), mat(COLORS.dark));
    ball.position.y = lift + h + r * 0.6;
    holder.add(ball);
  }
  return holder;
}

export function addLights(scene: THREE.Scene): void {
  scene.add(new THREE.HemisphereLight(0xffffff, 0xd8d8d8, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 0.9);
  sun.position.set(2, 6, 3);
  scene.add(sun);
}

/** Floor, ceiling and walls of a room; the walls (solids) are returned. */
export function buildRoom(scene: THREE.Scene, room: Rect, openings: Parameters<typeof wallsAround>[1] = [], floor: string | null = COLORS.floor): Rect[] {
  if (floor) scene.add(floorPatch(room, floor, 0));
  const ceiling = floorPatch(rect(room.x0 - WALL, room.x1 + WALL, room.z0 - WALL, room.z1 + WALL), COLORS.wall, WALL_HEIGHT);
  ceiling.rotation.x = Math.PI / 2;
  scene.add(ceiling);
  const walls = wallsAround(room, openings);
  for (const w of walls) scene.add(boxOver(w, 0, WALL_HEIGHT, COLORS.wall));
  return walls;
}

// ---- the world -------------------------------------------------------------------------------
export interface Start {
  x: number;
  z: number;
  yaw?: number;
}

/** The base of the planning worlds: player, collision with solids, touches, carrying,
 *  milestones and success. A task fills `solids`, says what can be touched and reacts. */
export abstract class RoomWorld implements TaskWorld {
  readonly scene = new THREE.Scene();
  player: Player;
  tick = 0;
  reached = 0;
  hits = 0;
  /** Ticks for which the movement keys are still ignored (after a fall). */
  frozen = 0;
  carried: Item | null = null;
  /** Things that block the player, by name. */
  protected solids = new Map<string, Rect>();
  protected done = false;
  protected readonly start: Start;
  private touchedBefore = new Set<string>();
  private pending: TaskEvent[] = [];
  private carriedMesh: THREE.Object3D | null = null;

  constructor(start: Start) {
    this.start = start;
    this.scene.background = new THREE.Color("#ffffff");
    this.player = new Player({ x: start.x, z: start.z, yaw: start.yaw ?? 0, pitch: START_PITCH, eyeHeight: 1.6, speed: 2.0, radius: RADIUS });
    addLights(this.scene);
  }

  /** What reacts to a touch now: name and outline. A touch starts when the player comes
   *  within TOUCH of it. */
  protected touchables(): Iterable<[string, Rect]> {
    return [];
  }

  /** A touch of `id` started in tick t. */
  protected onTouch(_id: string, _t: number): void {}

  /** Animations and timers, before the player moves. */
  protected update(_t: number): void {}

  /** After the player moved (plates, pushing, falling). `moving`: the direction of the walk
   *  keys in this tick as a unit vector, or null. */
  protected afterMove(_t: number, _moving: [number, number] | null): void {}

  /** Height of the floor under (x, z); 0 by default. */
  groundAt(_x: number, _z: number): number {
    return 0;
  }

  /** Task-specific ground truth for state(). */
  protected abstract taskState(): Record<string, unknown>;

  step(input: TickInput, t: number): void {
    this.tick = t;
    this.update(t);
    const p = this.player;
    const frozen = this.frozen > 0;
    if (frozen) this.frozen -= 1;
    const move: TickInput = frozen ? { keys: new Set(), yaw: input.yaw, pitch: input.pitch } : input;
    const before = [p.x, p.z];
    p.step(move, (nx, nz) => this.collide(before[0], before[1], nx, nz));
    p.stepVertical(!frozen && (input.pressed?.has("space") ?? false), (x, z) => this.groundAt(x, z));
    this.afterMove(t, walkDirection(move, p.yaw));
    const now = new Set<string>();
    for (const [id, r] of this.touchables()) if (circleHits(p.x, p.z, RADIUS + TOUCH, r)) now.add(id);
    for (const id of now) if (!this.touchedBefore.has(id)) this.onTouch(id, t);
    this.touchedBefore = now;
    this.placeCarried();
  }

  /** Move to (nx, nz) unless a solid is in the way; each axis on its own, so the player
   *  slides along walls. */
  protected collide(ox: number, oz: number, nx: number, nz: number): [number, number] {
    let x = nx;
    if (this.blocked(x, oz)) x = ox;
    let z = nz;
    if (this.blocked(x, z)) z = oz;
    return [x, z];
  }

  blocked(x: number, z: number): boolean {
    for (const r of this.solids.values()) if (circleHits(x, z, RADIUS, r)) return true;
    return false;
  }

  /** Is the player standing with its whole body on this rectangle? */
  standsOn(r: Rect): boolean {
    const p = this.player;
    return p.grounded && Math.abs(p.y - this.groundAt(p.x, p.z)) < 1e-6 && inside(r, p.x, p.z, RADIUS);
  }

  protected reach(k: number): void {
    while (this.reached < k) {
      this.reached += 1;
      this.pending.push({ type: "milestone", k: this.reached });
    }
  }

  protected succeed(): void {
    this.reach(MILESTONES);
    this.done = true;
  }

  /** The player fell (or similar): count it as a hit and put the player back to `to`. */
  protected fall(hazard: string, to: Start, extra: Record<string, unknown> = {}): void {
    this.hits += 1;
    const p = this.player;
    this.pending.push({ type: "hit", hazard, x: r6(p.x), z: r6(p.z), y: r6(p.y), ...extra });
    p.x = to.x;
    p.z = to.z;
    p.y = 0;
    p.vy = 0;
    p.grounded = true;
    p.jumpBuffer = 0;
    p.yaw = to.yaw ?? 0;
    p.pitch = START_PITCH;
    this.frozen = FREEZE_TICKS;
  }

  setCarried(item: Item | null): void {
    this.carried = item;
    if (this.carriedMesh) this.scene.remove(this.carriedMesh);
    this.carriedMesh = null;
    if (!item) return;
    const m = itemMesh(item, 0.08);
    // drawn over everything, so a wall in front of the player never hides it
    m.traverse((o) => {
      const mm = o as THREE.Mesh;
      if (mm.material) {
        for (const x of Array.isArray(mm.material) ? mm.material : [mm.material]) {
          x.depthTest = false;
          x.depthWrite = false;
        }
      }
      o.renderOrder = 10;
    });
    this.carriedMesh = m;
    this.scene.add(m);
  }

  /** The carried item in the lower right of the view, 0.5 m in front of the eye. */
  private placeCarried(): void {
    const m = this.carriedMesh;
    if (!m) return;
    const c = this.player.pose();
    const q = new THREE.Quaternion().setFromEuler(new THREE.Euler((c.pitch * Math.PI) / 180, (-c.yaw * Math.PI) / 180, 0, "YXZ"));
    const off = new THREE.Vector3(0.24, -0.2, -0.5).applyQuaternion(q);
    m.position.set(c.x + off.x, c.y + off.y, c.z + off.z);
    m.quaternion.copy(q).multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(0.35, 0.6, 0)));
  }

  camera(): CameraPose {
    return this.player.pose();
  }

  outcome(): "running" | "success" {
    return this.done ? "success" : "running";
  }

  events(): TaskEvent[] {
    const out = this.pending;
    this.pending = [];
    return out;
  }

  state(): Record<string, unknown> {
    const p = this.player;
    return {
      x: r6(p.x),
      z: r6(p.z),
      y: r6(p.y),
      yaw: r6(p.yaw),
      pitch: r6(p.pitch),
      grounded: p.grounded,
      carried: itemName(this.carried),
      reached: this.reached,
      hits: this.hits,
      frozen: this.frozen,
      ...this.taskState(),
    };
  }
}

/** Unit vector of the walk keys at this yaw, or null if none (or they cancel out). */
export function walkDirection(input: TickInput, yaw: number): [number, number] | null {
  const d = (yaw * Math.PI) / 180;
  const fx = Math.sin(d), fz = -Math.cos(d), rx = Math.cos(d), rz = Math.sin(d);
  let vx = 0, vz = 0;
  const k = input.keys;
  if (k.has("w")) { vx += fx; vz += fz; }
  if (k.has("s")) { vx -= fx; vz -= fz; }
  if (k.has("d")) { vx += rx; vz += rz; }
  if (k.has("a")) { vx -= rx; vz -= rz; }
  const n = Math.hypot(vx, vz);
  return n < 1e-9 ? null : [vx / n, vz / n];
}

export interface PlanningDef {
  id: string;
  title: string;
  sentence: string;
  description: string;
  create(seed: number): RoomWorld;
}

/** A planning task: the reflex tasks' controls, 4 milestones, 180 s. */
export function planningTask(def: PlanningDef): TaskSpec {
  return {
    id: def.id,
    title: def.title,
    category: "planning",
    sentence: def.sentence,
    description: def.description,
    keys: KEYS,
    pressKeys: ["space"],
    milestones: MILESTONES,
    timeLimitS: TIME_LIMIT_S,
    create: def.create,
  };
}

export const GO_GREEN = "Walk onto the green field.";
