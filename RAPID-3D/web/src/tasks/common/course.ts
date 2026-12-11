// The course shared by the reflex tasks (docs/reflex_tasks.md): a straight corridor, 4 m wide,
// in which safe zones and hazard sections alternate,
//
//   zone 0 | section 1 | zone 1 | section 2 | zone 2 | section 3 | zone 3 | section 4 | zone 4 (green)
//
// The player starts in zone 0 facing the goal, with the view pitched 15 degrees down. Touching
// anything red is a hit: the player goes back to the middle of the last zone it reached (movement
// keys ignored and no hits for 0.5 s), the clock keeps running, and the milestones stay reached.
// Milestone k is reached when the whole body is inside zone k for the first time; milestone 4
// (the green zone) is success. Each section is a little harder than the one before (the
// builders get the section's index). A course can also have one hazard that spans the whole
// corridor, zones included (R3's barrels); it may choose where across the zone to respawn. All hazards are periodic functions of the tick, so a section's logic is
// computed from the tick alone and never stored: the world can be copied cheaply (fork) by
// planners such as the scripted solver.
//
// Coordinates: x across the corridor (-2..2), s along it from the start wall; the three.js scene
// uses z = -s, so yaw 0 looks along the course.

import * as THREE from "three";
import { TICK_HZ } from "../../platform/constants.ts";
import { type TickInput } from "../../platform/input.ts";
import { Player } from "../../platform/player.ts";
import { Rng } from "../../platform/rng.ts";
import { type CameraPose, type TaskEvent, type TaskSpec, type TaskWorld } from "../../platform/task.ts";

export const WIDTH = 4;
export const HALF = WIDTH / 2;
export const ZONE = 2;
export const SECTIONS = 4;
export const WALL_HEIGHT = 3;
export const RADIUS = 0.3;
export const BODY_HEIGHT = 1.8;
export const START_PITCH = -15;
export const FREEZE_TICKS = Math.round(0.5 * TICK_HZ);
export const TIME_LIMIT_S = 120;

export const COLORS = {
  red: "#d62828",
  section: "#f7f7f7",
  zone: "#c9ced6",
  goal: "#2f9e44",
  wall: "#ffffff",
  line: "#5c636e",
};

export const SENTENCE = "Walk onto the green field without touching anything red.";
export const KEYS: Record<string, string> = {
  w: "move forward",
  s: "move backward",
  a: "move left",
  d: "move right",
  space: "jump (once at the start of each action or key press that holds it)",
};

/** The player's body: a cylinder from the feet (y) up BODY_HEIGHT. */
export interface Body {
  x: number;
  s: number;
  y: number;
}

/** A hazard section. Its logic is a function of the tick; render() only moves meshes. */
export interface Section {
  /** Scene objects of this section (built once, in world coordinates: z = -s). */
  readonly object: THREE.Object3D;
  /** Move the meshes to tick t. */
  render(t: number): void;
  /** Name of the red thing the body touches at tick t, or null. */
  touches(b: Body, t: number): string | null;
  /** Height of the ground under (x, s) at tick t (0 if not given). */
  groundAt?(x: number, s: number, t: number): number;
  /** Displacement [dx, ds] during tick t of a body standing at (x, s) at tick t - 1. */
  carry?(x: number, s: number, t: number): [number, number] | null;
  /** Ground truth for the log, at tick t. */
  state(t: number): Record<string, unknown>;
}

export interface SectionContext {
  /** 1..4 */
  index: number;
  /** Where the section starts and how long it is (s, m). */
  a: number;
  length: number;
  /** The task's seeded random numbers; sections draw in order 1..4. */
  rng: Rng;
}

/** A hazard over the whole course (zones included). */
export interface CourseHazard extends Section {
  /** x at which to respawn at s at tick t (default 0). */
  respawnX?(s: number, t: number): number;
}

export interface CourseDef {
  id: string;
  title: string;
  description: string;
  sectionLength: number;
  /** The course draws a white floor under each section unless this is false (pits). */
  floor?: boolean;
  build(ctx: SectionContext): Section;
  /** A hazard over the whole course, built after the sections (same Rng). */
  hazard?(lay: Layout, rng: Rng): CourseHazard;
}

// ---- geometry helpers ------------------------------------------------------------------------
export const mat = (color: string) => new THREE.MeshLambertMaterial({ color });

/** A box with its centre at (x, y, s) and size (w across, h up, d along). */
export function box(w: number, h: number, d: number, color: string, x = 0, y = 0, s = 0): THREE.Mesh {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat(color));
  m.position.set(x, y, -s);
  return m;
}

/** Dark outline of a mesh's box, so edges stay visible against white. */
export function outline(m: THREE.Mesh): THREE.LineSegments {
  const l = new THREE.LineSegments(new THREE.EdgesGeometry(m.geometry), new THREE.LineBasicMaterial({ color: COLORS.line }));
  m.add(l);
  return l;
}

/** A flat strip on the floor (or at height y) from s0 to s1 and x0 to x1. */
export function floorPatch(x0: number, x1: number, s0: number, s1: number, color: string, y = 0): THREE.Mesh {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(x1 - x0, s1 - s0), mat(color));
  m.rotation.x = -Math.PI / 2;
  m.position.set((x0 + x1) / 2, y, -(s0 + s1) / 2);
  return m;
}

/** Does a circle (the body seen from above) overlap the rectangle [x0, x1] x [s0, s1]? */
export function circleRect(x: number, s: number, r: number, x0: number, x1: number, s0: number, s1: number): boolean {
  const dx = Math.max(x0 - x, 0, x - x1);
  const ds = Math.max(s0 - s, 0, s - s1);
  return dx * dx + ds * ds < r * r;
}

/** Does the body's height range overlap [y0, y1]? */
export const overlapsY = (b: Body, y0: number, y1: number): boolean => b.y < y1 && b.y + BODY_HEIGHT > y0;

export const mod = (a: number, n: number): number => ((a % n) + n) % n;
const r6 = (v: number): number => Math.round(v * 1e6) / 1e6;

// ---- layout ----------------------------------------------------------------------------------
export interface Layout {
  length: number;
  sectionLength: number;
  /** Start of section k (k = 1..4) at index k - 1. */
  sectionStart: number[];
  /** Start of zone k (k = 0..4). */
  zoneStart: number[];
}

export function layout(sectionLength: number): Layout {
  const sectionStart = [1, 2, 3, 4].map((k) => ZONE + (k - 1) * (sectionLength + ZONE));
  return {
    length: (SECTIONS + 1) * ZONE + SECTIONS * sectionLength,
    sectionLength,
    sectionStart,
    zoneStart: [0, ...sectionStart.map((a) => a + sectionLength)],
  };
}

function buildScene(def: CourseDef, lay: Layout, sections: Section[], hazard: CourseHazard | null): THREE.Scene {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#ffffff");
  const L = lay.length;
  const wallMat = new THREE.MeshLambertMaterial({ color: COLORS.wall, side: THREE.DoubleSide });
  const bottom = -0.6;                          // walls reach into the pits
  const wallH = WALL_HEIGHT - bottom;
  for (const side of [-1, 1]) {
    const w = new THREE.Mesh(new THREE.PlaneGeometry(L, wallH), wallMat);
    w.rotation.y = Math.PI / 2;
    w.position.set(side * HALF, bottom + wallH / 2, -L / 2);
    scene.add(w);
  }
  for (const s of [0, L]) {
    const w = new THREE.Mesh(new THREE.PlaneGeometry(WIDTH, wallH), wallMat);
    w.position.set(0, bottom + wallH / 2, -s);
    scene.add(w);
  }
  const ceiling = new THREE.Mesh(new THREE.PlaneGeometry(WIDTH, L), wallMat);
  ceiling.rotation.x = Math.PI / 2;
  ceiling.position.set(0, WALL_HEIGHT, -L / 2);
  scene.add(ceiling);
  for (let k = 0; k <= SECTIONS; k++) {
    scene.add(floorPatch(-HALF, HALF, lay.zoneStart[k], lay.zoneStart[k] + ZONE, k === SECTIONS ? COLORS.goal : COLORS.zone, 0.001));
  }
  if (def.floor !== false) {
    for (const a of lay.sectionStart) scene.add(floorPatch(-HALF, HALF, a, a + lay.sectionLength, COLORS.section));
  }
  // dark lines where zones and sections meet, and along the foot of the walls
  for (const s of [...lay.sectionStart, ...lay.zoneStart.slice(1)]) scene.add(floorPatch(-HALF, HALF, s - 0.025, s + 0.025, COLORS.line, 0.002));
  for (const side of [-1, 1]) scene.add(floorPatch(side * HALF - 0.03, side * HALF + 0.03, 0, L, COLORS.line, 0.003));
  for (const sec of sections) scene.add(sec.object);
  if (hazard) scene.add(hazard.object);
  scene.add(new THREE.HemisphereLight(0xffffff, 0xd8d8d8, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 0.9);
  sun.position.set(2, 6, 3);
  scene.add(sun);
  return scene;
}

// ---- the world -------------------------------------------------------------------------------
interface Shared {
  def: CourseDef;
  lay: Layout;
  sections: Section[];
  hazard: CourseHazard | null;
  scene: THREE.Scene;
}

export class CourseWorld implements TaskWorld {
  readonly scene: THREE.Scene;
  readonly lay: Layout;
  readonly sections: Section[];
  readonly hazard: CourseHazard | null;
  player: Player;
  tick = 0;
  hits = 0;
  /** Milestones reached = the last zone reached (0..4). */
  reached = 0;
  /** Ticks for which the movement keys are still ignored after a hit. */
  frozen = 0;
  /** False in forks: they skip moving the meshes. */
  readonly render: boolean;
  private pending: TaskEvent[] = [];
  private readonly shared: Shared;

  constructor(shared: Shared, render = true) {
    this.shared = shared;
    this.scene = shared.scene;
    this.lay = shared.lay;
    this.sections = shared.sections;
    this.hazard = shared.hazard;
    this.render = render;
    this.player = new Player({ x: 0, z: -ZONE / 2, yaw: 0, pitch: START_PITCH, eyeHeight: 1.6, speed: 2.0, radius: RADIUS });
    if (render) {
      for (const sec of this.sections) sec.render(0);
      this.hazard?.render(0);
    }
  }

  /** An independent copy of the world's state that shares the (stateless) sections. */
  fork(): CourseWorld {
    const w = new CourseWorld(this.shared, false);
    w.player = this.player.clone();
    w.tick = this.tick;
    w.hits = this.hits;
    w.reached = this.reached;
    w.frozen = this.frozen;
    return w;
  }

  get s(): number {
    return -this.player.z;
  }

  /** The section (1..4) whose span contains s, or 0. */
  sectionAt(s: number): number {
    const k = this.lay.sectionStart.findIndex((a) => s >= a && s < a + this.lay.sectionLength);
    return k + 1;
  }

  groundAt(x: number, s: number, t: number): number {
    const k = this.sectionAt(s);
    return k ? (this.sections[k - 1].groundAt?.(x, s, t) ?? 0) : 0;
  }

  step(input: TickInput, t: number): void {
    this.tick = t;
    if (this.render) {
      for (const sec of this.sections) sec.render(t);
      this.hazard?.render(t);
    }
    const p = this.player;
    const frozen = this.frozen > 0;
    if (frozen) this.frozen -= 1;
    // a moving platform carries whoever stands on it
    if (p.grounded) {
      const k = this.sectionAt(this.s);
      const d = k ? this.sections[k - 1].carry?.(p.x, this.s, t) : null;
      if (d) {
        p.x += d[0];
        p.z -= d[1];
      }
    }
    const moveInput: TickInput = frozen ? { keys: new Set(), yaw: input.yaw, pitch: input.pitch } : input;
    p.step(moveInput, (nx, nz) => {
      const x = Math.max(-HALF + RADIUS, Math.min(HALF - RADIUS, nx));
      const s = Math.max(RADIUS, Math.min(this.lay.length - RADIUS, -nz));
      // below the ground there (in a pit): its walls cannot be walked through
      if (p.y < this.groundAt(x, s, t) - 1e-6) return [p.x, p.z];
      return [x, -s];
    });
    p.stepVertical(!frozen && (input.pressed?.has("space") ?? false), (x, z) => this.groundAt(x, -z, t));

    const body: Body = { x: p.x, s: this.s, y: p.y };
    if (!frozen) {                                 // no hits while frozen after a respawn
      for (let k = 0; k <= SECTIONS; k++) {
        let hazard: string | null = null;
        if (k === 0) {
          hazard = this.hazard?.touches(body, t) ?? null;
        } else {
          const a = this.lay.sectionStart[k - 1];
          if (body.s + RADIUS <= a || body.s - RADIUS >= a + this.lay.sectionLength) continue;
          hazard = this.sections[k - 1].touches(body, t);
        }
        if (hazard) {
          this.hits += 1;
          const section = this.sectionAt(body.s);
          this.pending.push({ type: "hit", hazard, section: section || null, zone: section ? null : this.zoneAt(body.s), x: r6(body.x), s: r6(body.s), y: r6(body.y) });
          this.respawn(t);
          return;
        }
      }
    }
    while (this.reached < SECTIONS && p.grounded && body.s >= this.lay.zoneStart[this.reached + 1] + RADIUS) {
      this.reached += 1;
      this.pending.push({ type: "milestone", k: this.reached });
    }
  }

  /** The zone (0..4) whose span contains s, or -1. */
  zoneAt(s: number): number {
    return this.lay.zoneStart.findIndex((z) => s >= z && s < z + ZONE);
  }

  private respawn(t: number): void {
    const p = this.player;
    const s = this.lay.zoneStart[this.reached] + ZONE / 2;
    p.x = this.hazard?.respawnX?.(s, t) ?? 0;
    p.z = -s;
    p.y = 0;
    p.vy = 0;
    p.grounded = true;
    p.jumpBuffer = 0;
    p.yaw = 0;
    p.pitch = START_PITCH;
    this.frozen = FREEZE_TICKS;
  }

  camera(): CameraPose {
    return this.player.pose();
  }

  outcome(): "running" | "success" {
    return this.reached === SECTIONS ? "success" : "running";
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
      s: r6(this.s),
      y: r6(p.y),
      yaw: r6(p.yaw),
      pitch: r6(p.pitch),
      grounded: p.grounded,
      hits: this.hits,
      reached: this.reached,
      frozen: this.frozen,
      sections: this.sections.map((sec) => sec.state(this.tick)),
      ...(this.hazard ? { hazard: this.hazard.state(this.tick) } : {}),
    };
  }
}

/** A reflex task made of the course and one kind of hazard section. */
export function courseTask(def: CourseDef): TaskSpec {
  return {
    id: def.id,
    title: def.title,
    category: "reflex",
    sentence: SENTENCE,
    description: def.description,
    keys: KEYS,
    pressKeys: ["space"],
    milestones: SECTIONS,
    timeLimitS: TIME_LIMIT_S,
    create(seed: number): CourseWorld {
      const lay = layout(def.sectionLength);
      const rng = new Rng(seed);
      const sections = lay.sectionStart.map((a, i) => def.build({ index: i + 1, a, length: def.sectionLength, rng }));
      const hazard = def.hazard?.(lay, rng) ?? null;
      return new CourseWorld({ def, lay, sections, hazard, scene: buildScene(def, lay, sections, hazard) });
    },
  };
}

/** A section without hazards (for courses whose only hazard spans the whole corridor). */
export function emptySection(): Section {
  return { object: new THREE.Group(), render() {}, touches: () => null, state: () => ({}) };
}
