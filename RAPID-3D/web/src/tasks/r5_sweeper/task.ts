// R5 Sweeper, the fastest reflex task (docs/reflex_tasks.md): in the middle of each section a
// red post carries arms 0.4 m above the floor and 2.3 m long that turn around it. Crossing
// takes longer than the time between two arms, so the player has to jump over them. The
// sections get harder one by one: 2 arms turning once in 5 s (a point is swept every 2.5 s),
// then 3 and 4 arms, and at the end 4 arms turning once in 4 s (every 1 s). The direction of
// rotation is fixed; the seed sets each start angle.

import * as THREE from "three";
import { COLORS, HALF, RADIUS, type Section, type SectionContext, box, courseTask, mat, mod, overlapsY } from "../common/course.ts";

export const SWEEPER = {
  arm: 2.3,
  /** height of the arms' centre and their cross-section */
  height: 0.4,
  thick: 0.15,
  postRadius: 0.15,
  postHeight: 1.0,
};

/** Per section (1..4): number of arms and ticks per turn. */
export const LEVELS = [
  { arms: 2, turnTicks: 300 },
  { arms: 3, turnTicks: 300 },
  { arms: 4, turnTicks: 300 },
  { arms: 4, turnTicks: 240 },
];

/** Angle of arm 0 at tick t, in radians, in the (x, s) plane; arm k at + k * 360 / arms degrees. */
export const sweeperAngle = (t: number, phase: number, turnTicks: number): number => (2 * Math.PI * mod(t + phase, turnTicks)) / turnTicks;

function build({ a, length, index, rng }: SectionContext): Section {
  const { arms, turnTicks } = LEVELS[index - 1];
  const phase = rng.int(0, Math.round(turnTicks / arms) - 1);
  const mid = a + length / 2;
  const group = new THREE.Group();
  const post = new THREE.Mesh(new THREE.CylinderGeometry(SWEEPER.postRadius, SWEEPER.postRadius, SWEEPER.postHeight, 20), mat(COLORS.red));
  post.position.set(0, SWEEPER.postHeight / 2, -mid);
  group.add(post);
  const cross = new THREE.Group();
  cross.position.set(0, SWEEPER.height, -mid);
  for (let k = 0; k < arms; k++) {
    const arm = box(SWEEPER.arm, SWEEPER.thick, SWEEPER.thick, COLORS.red, SWEEPER.arm / 2, 0, 0);
    const holder = new THREE.Group();
    holder.rotation.y = (2 * Math.PI * k) / arms;
    holder.add(arm);
    cross.add(holder);
  }
  group.add(cross);
  // the slots in the side walls through which the arms pass
  const reach = Math.sqrt(SWEEPER.arm ** 2 - HALF ** 2);
  for (const side of [-1, 1]) {
    const slot = new THREE.Mesh(new THREE.PlaneGeometry(2 * reach + 0.2, SWEEPER.thick + 0.06), new THREE.MeshLambertMaterial({ color: COLORS.line, side: THREE.DoubleSide }));
    slot.rotation.y = Math.PI / 2;
    slot.position.set(side * (HALF - 0.005), SWEEPER.height, -mid);
    group.add(slot);
  }
  const reachHit = RADIUS + SWEEPER.thick / 2;
  return {
    object: group,
    render(t) {
      cross.rotation.y = sweeperAngle(t, phase, turnTicks);
    },
    touches(b, t) {
      const px = b.x, ps = b.s - mid;
      if (px * px + ps * ps < (RADIUS + SWEEPER.postRadius) ** 2 && overlapsY(b, 0, SWEEPER.postHeight)) return "post";
      if (!overlapsY(b, SWEEPER.height - SWEEPER.thick / 2, SWEEPER.height + SWEEPER.thick / 2)) return null;
      const th = sweeperAngle(t, phase, turnTicks);
      for (let k = 0; k < arms; k++) {
        const ux = Math.cos(th + (2 * Math.PI * k) / arms), us = Math.sin(th + (2 * Math.PI * k) / arms);
        const l = Math.max(0, Math.min(SWEEPER.arm, px * ux + ps * us));
        const dx = px - l * ux, ds = ps - l * us;
        if (dx * dx + ds * ds < reachHit * reachHit) return "sweeper";
      }
      return null;
    },
    state: (t) => ({ arms, turn_ticks: turnTicks, phase, angle_deg: Math.round(((sweeperAngle(t, phase, turnTicks) * 180) / Math.PI) * 1e4) / 1e4 }),
  };
}

export default courseTask({
  id: "r5_sweeper",
  title: "R5 Sweeper",
  description: "Reflex, fastest. Red arms sweep low over the floor; jump over them to get past. Each section has more or faster arms.",
  sectionLength: 5,
  build,
});
