// R1 Sliders, the slowest reflex task (docs/reflex_tasks.md): red blocks slide across the
// corridor from wall to wall and back. Stand aside, wait until a block moves away, walk past.
// The sections get harder one by one: one slow row of blocks first, two faster rows at the
// end. Between two rows there is room to stop. The seed sets each block's phase (start
// position and direction).

import * as THREE from "three";
import { COLORS, HALF, RADIUS, type Section, type SectionContext, box, circleRect, courseTask, mod, outline, overlapsY } from "../common/course.ts";

export const SLIDER = { width: 1.2, depth: 0.8, height: 1.2 };

/** Per section (1..4): block speed in m/s and the rows' distances from the section start. */
export const LEVELS = [
  { speed: 0.35, rows: [2.5] },
  { speed: 0.5, rows: [2.5] },
  { speed: 0.5, rows: [1.4, 3.6] },
  { speed: 0.65, rows: [1.4, 3.6] },
];

/** Ticks for one trip from wall to wall and back at this speed. */
export const sliderPeriod = (speed: number): number => Math.round(((2 * (2 * HALF - SLIDER.width)) / speed) * 60);

/** Centre x of a block at tick t: from wall to wall and back at constant speed. */
export function sliderX(t: number, phase: number, speed: number): number {
  const period = sliderPeriod(speed);
  const travel = 2 * HALF - SLIDER.width;
  const u = mod(t + phase, period) / period;
  return -travel / 2 + travel * (u < 0.5 ? 2 * u : 2 - 2 * u);
}

function build({ a, index, rng }: SectionContext): Section {
  const { speed, rows } = LEVELS[index - 1];
  const group = new THREE.Group();
  const w = SLIDER.width / 2, d = SLIDER.depth / 2;
  const blocks = rows.map((row) => {
    const phase = rng.int(0, sliderPeriod(speed) - 1);
    const s = a + row;
    const m = box(SLIDER.width, SLIDER.height, SLIDER.depth, COLORS.red, 0, SLIDER.height / 2, s);
    outline(m);
    group.add(m);
    return { phase, s, m };
  });
  return {
    object: group,
    render(t) {
      for (const b of blocks) b.m.position.x = sliderX(t, b.phase, speed);
    },
    touches(body, t) {
      for (const b of blocks) {
        const x = sliderX(t, b.phase, speed);
        if (circleRect(body.x, body.s, RADIUS, x - w, x + w, b.s - d, b.s + d) && overlapsY(body, 0, SLIDER.height)) return "slider";
      }
      return null;
    },
    state: (t) => ({ speed, blocks: blocks.map((b) => ({ phase: b.phase, s: b.s, x: Math.round(sliderX(t, b.phase, speed) * 1e6) / 1e6 })) }),
  };
}

export default courseTask({
  id: "r1_sliders",
  title: "R1 Sliders",
  description: "Reflex, slowest. Red blocks slide across the corridor; pass them without being touched. Each section is a little harder.",
  sectionLength: 5,
  build,
});
