// P2 Workshop (docs/planning_tasks.md): one room. An object floats above a green pad by the
// right wall: the order. Two stands by the left wall hand out small plain white objects (a cube
// and a sphere). Five grey machines stand by the far wall, each marked with a white symbol on its
// front. Walking into a machine while carrying an object puts the object in; after 2 s (the light
// strip on its front blinks, then stays white) the machine is done, the changed object lies on
// top. Walking into it with empty hands takes the object; walking into it while carrying one
// swaps the two (the carried object goes in and is worked on), so a machine is never blocked by
// a finished object nobody wants. While a machine works it takes nothing. Each machine changes one thing:
// it paints an object in one colour, turns it into one shape, puts a dark ball on top of it, or
// puts it on a dark round base. The seed decides which machine does what; the symbols say nothing
// about it. The ordered object has a ball on top, a base, and a colour and a shape that no white
// object has, so it needs four machines; the fifth paints another colour or makes another shape.
// Walking onto the green pad with the ordered object is success; with anything else the floating
// order shakes. Walking into a stand while carrying something swaps it for a fresh white object.
//
// Milestones: k = 1, 2, 3: carrying an object from a machine that has k of the order's four
// properties (colour, shape, ball on top, base); 4 = the ordered object delivered (success).

import * as THREE from "three";
import { Rng } from "../../platform/rng.ts";
import {
  COLORS, type Item, type ItemColor, type Rect, RoomWorld, type Shape, boxOver, buildRoom, floorPatch, inside, itemMesh,
  itemName, planningTask, rect, sameItem, square,
} from "../common/rooms.ts";

export const ROOM: Rect = rect(-4, 4, -8, 0);
export const PAD: Rect = rect(2.8, 4, -4.6, -3.4);
export const WORK_TICKS = 120;
export const SHAKE_TICKS = 20;
export const MACHINE = { width: 1.1, depth: 0.8, height: 1.0 };
export const MACHINE_X = [-3.2, -1.6, 0, 1.6, 3.2];
export const STAND = { size: 0.6, height: 0.9, x: -3.5, z: [-3, -5] };
const COLORS_ORDER: ItemColor[] = ["blue", "yellow", "purple", "cyan"];
const SHAPES_ORDER: Shape[] = ["cone", "cylinder", "ring", "pyramid"];
const RAW: Item[] = [{ shape: "cube", color: "white" }, { shape: "sphere", color: "white" }];

export type Effect = { kind: "paint"; color: ItemColor } | { kind: "shape"; shape: Shape } | { kind: "top" } | { kind: "base" };
export function apply(e: Effect, i: Item): Item {
  switch (e.kind) {
    case "paint": return { ...i, color: e.color };
    case "shape": return { ...i, shape: e.shape };
    case "top": return { ...i, top: true };
    case "base": return { ...i, base: true };
  }
}
export const effectName = (e: Effect): string => (e.kind === "paint" ? `paint ${e.color}` : e.kind === "shape" ? `shape ${e.shape}` : e.kind);

/** How many of the order's four properties an object has. */
export const matches = (i: Item, order: Item): number =>
  Number(i.color === order.color) + Number(i.shape === order.shape) + Number(!!i.top === !!order.top) + Number(!!i.base === !!order.base);

export interface Machine {
  id: string;
  x: number;
  rect: Rect;
  effect: Effect;
  /** The object inside (being worked on or done), and when it went in. */
  item: Item | null;
  since: number;
  lamp: THREE.Mesh;
  shown: THREE.Object3D | null;
}

export interface Stand {
  id: string;
  rect: Rect;
  item: Item;
}

export class WorkshopWorld extends RoomWorld {
  readonly order: Item;
  readonly machines: Machine[];
  readonly stands: Stand[];
  private readonly orderMesh: THREE.Object3D;
  private shakeFrom = -1e9;
  private onPad = false;

  constructor(seed: number) {
    super({ x: 0, z: -1, yaw: 0 });
    const rng = new Rng(seed);
    const s = this.scene;
    buildRoom(s, ROOM).forEach((w, i) => this.solids.set(`wall${i}`, w));
    const color = rng.pick(COLORS_ORDER);
    const shape = rng.pick(SHAPES_ORDER);
    this.order = { shape, color, top: true, base: true };
    const decoy: Effect = rng.float() < 0.5
      ? { kind: "paint", color: rng.pick(COLORS_ORDER.filter((c) => c !== color)) }
      : { kind: "shape", shape: rng.pick(SHAPES_ORDER.filter((x) => x !== shape)) };
    const effects = rng.shuffle<Effect>([{ kind: "paint", color }, { kind: "shape", shape }, { kind: "top" }, { kind: "base" }, decoy]);
    const symbols = rng.shuffle([0, 1, 2, 3, 4]);
    this.machines = MACHINE_X.map((x, i) => {
      const r = rect(x - MACHINE.width / 2, x + MACHINE.width / 2, ROOM.z0, ROOM.z0 + MACHINE.depth);
      const id = `machine${i}`;
      this.solids.set(id, r);
      s.add(boxOver(r, 0, MACHINE.height, COLORS.machine));
      s.add(symbol(symbols[i], x, r.z1 + 0.005));
      // the lamp: a strip across the front, above the symbol
      const lamp = new THREE.Mesh(new THREE.PlaneGeometry(0.6, 0.08), new THREE.MeshBasicMaterial({ color: COLORS.dark }));
      lamp.position.set(x, 0.88, r.z1 + 0.006);
      s.add(lamp);
      return { id, x, rect: r, effect: effects[i], item: null, since: 0, lamp, shown: null };
    });
    const raw = rng.shuffle(RAW);
    this.stands = STAND.z.map((z, i) => {
      const r = square(STAND.x, z, STAND.size);
      const id = `stand${i}`;
      this.solids.set(id, r);
      s.add(boxOver(r, 0, STAND.height, COLORS.door));
      const m = itemMesh(raw[i], 0.3);
      m.position.set(STAND.x, STAND.height, z);
      s.add(m);
      return { id, rect: r, item: raw[i] };
    });
    s.add(floorPatch(PAD, COLORS.goal, 0.002));
    this.orderMesh = itemMesh(this.order, 0.3);
    this.orderMesh.position.set((PAD.x0 + PAD.x1) / 2, 1.4, (PAD.z0 + PAD.z1) / 2);
    s.add(this.orderMesh);
  }

  /** "idle", "working" or "done". */
  machineState(m: Machine, t = this.tick): "idle" | "working" | "done" {
    if (!m.item) return "idle";
    return t - m.since < WORK_TICKS ? "working" : "done";
  }

  protected touchables(): Iterable<[string, Rect]> {
    return [...this.machines.map((m): [string, Rect] => [m.id, m.rect]), ...this.stands.map((x): [string, Rect] => [x.id, x.rect])];
  }

  protected onTouch(id: string, t: number): void {
    const stand = this.stands.find((x) => x.id === id);
    if (stand) {
      this.setCarried({ ...stand.item });
      return;
    }
    const m = this.machines.find((x) => x.id === id)!;
    const st = this.machineState(m, t);
    if (st === "idle" && this.carried) {
      m.item = apply(m.effect, this.carried);
      m.since = t;
      this.setCarried(null);
    } else if (st === "done") {
      // take the finished object; a carried one goes in instead
      const out = m.item!;
      m.item = this.carried ? apply(m.effect, this.carried) : null;
      m.since = t;
      this.setCarried(out);
      this.reach(Math.min(3, matches(this.carried!, this.order)));
    }
  }

  protected update(t: number): void {
    this.orderMesh.rotation.y = t * 0.02;
    const sh = t - this.shakeFrom;
    this.orderMesh.position.x = (PAD.x0 + PAD.x1) / 2 + (sh >= 0 && sh < SHAKE_TICKS ? 0.05 * Math.sin(sh * 1.6) : 0);
    for (const m of this.machines) {
      const st = this.machineState(m, t);
      const on = st === "done" || (st === "working" && Math.floor((t - m.since) / 10) % 2 === 0);
      (m.lamp.material as THREE.MeshBasicMaterial).color.set(on ? "#f8f9fa" : COLORS.dark);
      const want = st === "done" ? m.item : null;
      const has = m.shown?.userData.item as Item | undefined;
      if (!sameItem(want, has ?? null) || (!want && m.shown)) {
        if (m.shown) this.scene.remove(m.shown);
        m.shown = null;
        if (want) {
          m.shown = itemMesh(want, 0.3);
          m.shown.userData.item = want;
          m.shown.position.set(m.x - 0.1, MACHINE.height, (m.rect.z0 + m.rect.z1) / 2);
          this.scene.add(m.shown);
        }
      }
    }
  }

  protected afterMove(t: number): void {
    const p = this.player;
    const on = inside(PAD, p.x, p.z);
    if (!this.done && on && sameItem(this.carried, this.order)) {
      this.setCarried(null);
      this.succeed();
    } else if (on && !this.onPad && this.carried) {
      this.shakeFrom = t;                 // a wrong object: the order shakes
    }
    this.onPad = on;
  }

  protected taskState(): Record<string, unknown> {
    return {
      order: itemName(this.order),
      machines: this.machines.map((m) => ({ effect: effectName(m.effect), state: this.machineState(m), item: itemName(m.item) })),
    };
  }
}

/** White symbol k (circle, triangle, square, cross, diamond) on a machine's front at (x, z). */
function symbol(k: number, x: number, z: number): THREE.Object3D {
  const white = new THREE.MeshBasicMaterial({ color: "#f8f9fa" });
  let m: THREE.Object3D;
  if (k === 3) {
    m = new THREE.Group();
    for (const a of [Math.PI / 4, -Math.PI / 4]) {
      const bar = new THREE.Mesh(new THREE.PlaneGeometry(0.36, 0.09), white);
      bar.rotation.z = a;
      m.add(bar);
    }
  } else {
    m = new THREE.Mesh(k === 0 ? new THREE.CircleGeometry(0.18, 32) : k === 1 ? new THREE.CircleGeometry(0.22, 3) : new THREE.PlaneGeometry(k === 4 ? 0.24 : 0.3, k === 4 ? 0.24 : 0.3), white);
  }
  if (k === 1) m.rotation.z = Math.PI / 2;
  if (k === 4) m.rotation.z = Math.PI / 4;
  m.position.set(x, 0.55, z);
  return m;
}

export default planningTask({
  id: "p2_workshop",
  title: "P2 Workshop",
  sentence: "Bring an object like the one floating above the green pad onto the green pad.",
  description: "Planning. A workshop with machines and stands of plain objects. Make what is ordered and deliver it.",
  create: (seed) => new WorkshopWorld(seed),
});
