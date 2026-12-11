// R4 Gates (docs/reflex_tasks.md): in the middle of each section two red sliding doors close
// the corridor. Every 2.5 s they open a 1.2 m doorway (0.1 s to open, 0.1 s to close), for
// 1.6 s at the first gate down to 0.8 s at the last. Touching a door, or being caught by it,
// is a hit. The moment the doors open can only be predicted from the period. The seed sets
// each gate's phase.

import * as THREE from "three";
import { COLORS, HALF, RADIUS, type Section, type SectionContext, WALL_HEIGHT, box, circleRect, courseTask, mod, outline } from "../common/course.ts";

export const GATE = { doorway: 1.2, thickness: 0.2, periodTicks: 150, moveTicks: 6 };

/** Per section (1..4): how long the doors stay fully open, in ticks (1.6, 1.3, 1.0, 0.8 s). */
export const OPEN_TICKS = [96, 78, 60, 48];

/** 1 = closed, 0 = fully open, at tick t. A cycle starts with the doors opening. */
export function gateClosed(t: number, phase: number, openTicks: number): number {
  const c = mod(t + phase, GATE.periodTicks);
  const { moveTicks: m } = GATE;
  const o = openTicks;
  if (c < m) return 1 - c / m;
  if (c < m + o) return 0;
  if (c < 2 * m + o) return (c - m - o + 1) / m;
  return 1;
}

/** Half the width of the gap between the doors at tick t. */
export const gateGap = (t: number, phase: number, openTicks: number): number => (GATE.doorway / 2) * (1 - gateClosed(t, phase, openTicks));

function build({ a, length, index, rng }: SectionContext): Section {
  const open = OPEN_TICKS[index - 1];
  const phase = rng.int(0, GATE.periodTicks - 1);
  const mid = a + length / 2;
  const d = GATE.thickness / 2;
  const group = new THREE.Group();
  const doors = [-1, 1].map((side) => {
    const m = box(1, WALL_HEIGHT, GATE.thickness, COLORS.red, 0, WALL_HEIGHT / 2, mid);
    outline(m);
    group.add(m);
    return { side, m };
  });
  return {
    object: group,
    render(t) {
      const g = gateGap(t, phase, open);
      for (const { side, m } of doors) {
        m.scale.x = HALF - g;
        m.position.x = side * (g + (HALF - g) / 2);
      }
    },
    touches(b, t) {
      const g = gateGap(t, phase, open);
      const hit = circleRect(b.x, b.s, RADIUS, -HALF, -g, mid - d, mid + d) || circleRect(b.x, b.s, RADIUS, g, HALF, mid - d, mid + d);
      return hit ? "gate" : null;
    },
    state: (t) => ({ phase, open_ticks: open, closed: Math.round(gateClosed(t, phase, open) * 1e6) / 1e6 }),
  };
}

export default courseTask({
  id: "r4_gates",
  title: "R4 Gates",
  description: "Reflex, fast. Red doors open only briefly; time your run through the doorway. Each gate stays open a little shorter.",
  sectionLength: 3,
  build,
});
