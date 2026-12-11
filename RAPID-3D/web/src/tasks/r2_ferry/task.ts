// R2 Ferry (docs/reflex_tasks.md): each section is a pit 0.5 m deep with a red bottom. A
// platform 2 m long shuttles over it: it waits at the near edge, travels 2 m, waits at the far
// edge and travels back. Step on, stop, ride, step off; falling in is a hit. The player stands
// on the platform while its centre point is over it, and is carried along. The sections get
// harder one by one: shorter waits, a faster platform. The seed sets each platform's phase.

import * as THREE from "three";
import { COLORS, HALF, type Section, type SectionContext, WIDTH, box, courseTask, floorPatch, mod, outline } from "../common/course.ts";

export const FERRY = { depth: 0.5, length: 2.0, thickness: 0.2, travel: 2.0 };

/** Per section (1..4): how long the platform waits at each edge and takes for the 2 m (ticks). */
export const LEVELS = [
  { waitTicks: 180, moveTicks: 300 },   // waits 3.0 s, 0.4 m/s
  { waitTicks: 150, moveTicks: 240 },   // 2.5 s, 0.5 m/s
  { waitTicks: 120, moveTicks: 200 },   // 2.0 s, 0.6 m/s
  { waitTicks: 90, moveTicks: 171 },    // 1.5 s, 0.7 m/s
];

export type FerryLevel = (typeof LEVELS)[number];
export const ferryPeriod = (lv: FerryLevel): number => 2 * (lv.waitTicks + lv.moveTicks);

/** How far the platform is from the near edge at tick t (0..2 m). */
export function ferryOffset(t: number, phase: number, lv: FerryLevel): number {
  const c = mod(t + phase, ferryPeriod(lv));
  const { waitTicks: w, moveTicks: m } = lv;
  const travel = FERRY.travel;
  if (c < w) return 0;
  if (c < w + m) return ((c - w) / m) * travel;
  if (c < 2 * w + m) return travel;
  return travel - ((c - 2 * w - m) / m) * travel;
}

function build({ a, length, index, rng }: SectionContext): Section {
  const lv = LEVELS[index - 1];
  const phase = rng.int(0, ferryPeriod(lv) - 1);
  const group = new THREE.Group();
  group.add(floorPatch(-HALF, HALF, a, a + length, COLORS.red, -FERRY.depth));
  const faceMat = new THREE.MeshLambertMaterial({ color: COLORS.section, side: THREE.DoubleSide });
  for (const s of [a, a + length]) {
    const face = new THREE.Mesh(new THREE.PlaneGeometry(WIDTH, FERRY.depth), faceMat);
    face.position.set(0, -FERRY.depth / 2, -s);
    group.add(face);
  }
  const platform = box(WIDTH, FERRY.thickness, FERRY.length, COLORS.section, 0, -FERRY.thickness / 2, a + FERRY.length / 2);
  outline(platform);
  group.add(platform);
  const on = (s: number, off: number) => s >= a + off && s <= a + off + FERRY.length;
  return {
    object: group,
    render(t) {
      platform.position.z = -(a + ferryOffset(t, phase, lv) + FERRY.length / 2);
    },
    touches: (b) => (b.y <= -FERRY.depth + 1e-6 ? "pit" : null),
    groundAt: (_x, s, t) => (on(s, ferryOffset(t, phase, lv)) ? 0 : -FERRY.depth),
    carry(_x, s, t) {
      const before = ferryOffset(t - 1, phase, lv);
      return on(s, before) ? [0, ferryOffset(t, phase, lv) - before] : null;
    },
    state: (t) => ({ ...lv, phase, offset: Math.round(ferryOffset(t, phase, lv) * 1e6) / 1e6 }),
  };
}

export default courseTask({
  id: "r2_ferry",
  title: "R2 Ferry",
  description: "Reflex, slow. A platform carries you over red pits; get on and off while it waits at the edges. Each section is a little harder.",
  sectionLength: 4,
  floor: false,
  build,
});
