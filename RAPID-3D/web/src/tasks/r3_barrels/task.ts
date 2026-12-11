// R3 Barrels (docs/reflex_tasks.md): red barrels roll out of three openings in the end wall,
// behind the green field, and down the whole corridor toward the player, in 3 lanes. They drop
// into slots just before the start zone, which stays safe; the other zones are on their way, so
// in this task only zone 0 is safe. Lanes and spacing are random (one barrel every 0.4-1.6 s,
// 1 s on average; at least 1.5 s between two barrels in the same lane), so the next barrel
// can't be predicted from a pattern, but the whole corridor can be seen ahead. The barrels slow
// down as they roll (rolling friction): about 3.7 m/s in section 4, 1.5 m/s at the slots, so
// each section is a little harder than the one before. Change lane or jump over. The seed sets
// the schedule.
// After a hit the player comes back in the lane of its zone that stays free longest.

import * as THREE from "three";
import { COLORS, type CourseHazard, type Layout, RADIUS, TIME_LIMIT_S, circleRect, courseTask, emptySection, floorPatch, mat, overlapsY } from "../common/course.ts";
import { type Rng } from "../../platform/rng.ts";

export const BARREL = {
  lanes: [-4 / 3, 0, 4 / 3],
  length: 1.1,
  radius: 0.25,
  /** ticks between two barrels (any lanes), drawn uniformly, and between two in the same lane */
  gapTicks: [24, 96] as const,
  sameLaneTicks: 90,
  /** speed (m/s) where the barrels come out of the end wall and where they drop out */
  vFar: 4.0,
  vNear: 1.5,
  /** start, behind the end wall, and the slot, from the start of section 1 */
  behindWall: 0.5,
  slot: 0.6,
};

/** One barrel leaving the end wall: tick and lane. */
export interface Spawn {
  tick: number;
  lane: number;
}

/** The random schedule of an episode, up to tick `until`: a random gap after each barrel, and a
 *  random lane among those without a barrel in the last `sameLaneTicks` (if there is none, the
 *  barrel waits until one is free). */
export function schedule(rng: Rng, until: number): Spawn[] {
  const out: Spawn[] = [];
  const last = [-Infinity, -Infinity, -Infinity];
  let t = rng.int(0, BARREL.gapTicks[1]);
  while (t < until) {
    let free = [0, 1, 2].filter((l) => t - last[l] >= BARREL.sameLaneTicks);
    if (free.length === 0) {
      t = Math.min(...last) + BARREL.sameLaneTicks;
      free = [0, 1, 2].filter((l) => t - last[l] >= BARREL.sameLaneTicks);
    }
    const lane = rng.pick(free);
    out.push({ tick: t, lane });
    last[lane] = t;
    t += rng.int(BARREL.gapTicks[0], BARREL.gapTicks[1]);
  }
  return out;
}

/** The track of a course: where barrels start and drop out, and their speed v(s) = alpha + beta s. */
export interface Track {
  s0: number;
  sEnd: number;
  alpha: number;
  beta: number;
  /** ticks from start to the slot */
  life: number;
}

export function track(lay: Layout): Track {
  const s0 = lay.length + BARREL.behindWall;
  const sEnd = lay.sectionStart[0] + BARREL.slot;
  const beta = (BARREL.vFar - BARREL.vNear) / (s0 - sEnd);
  const alpha = BARREL.vNear - beta * sEnd;
  const c = alpha / beta;
  return { s0, sEnd, alpha, beta, life: Math.ceil((Math.log((s0 + c) / (sEnd + c)) / beta) * 60) };
}

export interface Barrel {
  lane: number;
  /** centre along the course, and speed (m/s, toward the start) */
  s: number;
  v: number;
}

/** The barrels on the track at tick t. ds/dt = -(alpha + beta s), so
 *  s(tau) = (s0 + alpha/beta) e^(-beta tau) - alpha/beta. */
export function barrelsAt(t: number, tr: Track, spawns: readonly Spawn[]): Barrel[] {
  const c = tr.alpha / tr.beta;
  const out: Barrel[] = [];
  for (const sp of spawns) {
    if (sp.tick > t) break;
    if (t >= sp.tick + tr.life) continue;
    const s = (tr.s0 + c) * Math.exp((-tr.beta * (t - sp.tick)) / 60) - c;
    out.push({ lane: sp.lane, s, v: tr.alpha + tr.beta * s });
  }
  return out;
}

const touching = (bodyX: number, bodyS: number, b: Barrel): boolean => {
  const x = BARREL.lanes[b.lane];
  return circleRect(bodyX, bodyS, RADIUS, x - BARREL.length / 2, x + BARREL.length / 2, b.s - BARREL.radius, b.s + BARREL.radius);
};

function hazard(lay: Layout, rng: Rng): CourseHazard {
  const tr = track(lay);
  // a little past the time limit, so the replay of a finished episode never runs out of barrels
  const spawns = schedule(rng, TIME_LIMIT_S * 60 + 600);
  const group = new THREE.Group();
  // the openings in the end wall and the slots before the start zone
  const holeMat = new THREE.MeshLambertMaterial({ color: COLORS.line, side: THREE.DoubleSide });
  for (const x of BARREL.lanes) {
    const hole = new THREE.Mesh(new THREE.PlaneGeometry(BARREL.length + 0.1, 2 * BARREL.radius + 0.1), holeMat);
    hole.position.set(x, BARREL.radius + 0.05, -(lay.length - 0.01));
    group.add(hole);
    group.add(floorPatch(x - BARREL.length / 2, x + BARREL.length / 2, tr.sEnd - BARREL.radius, tr.sEnd + BARREL.radius, COLORS.line, 0.004));
  }
  const geo = new THREE.CylinderGeometry(BARREL.radius, BARREL.radius, BARREL.length, 24);
  geo.rotateZ(Math.PI / 2);
  const pool = Array.from({ length: Math.ceil(tr.life / BARREL.gapTicks[0]) + 1 }, () => {
    const m = new THREE.Mesh(geo, [mat(COLORS.red), mat("#8f1b1b"), mat("#8f1b1b")]);
    m.visible = false;
    group.add(m);
    return m;
  });
  return {
    object: group,
    render(t) {
      const bs = barrelsAt(t, tr, spawns);
      pool.forEach((m, i) => {
        const b = bs[i];
        m.visible = !!b;
        if (!b) return;
        m.position.set(BARREL.lanes[b.lane], BARREL.radius, -b.s);
        m.rotation.x = (tr.s0 - b.s) / BARREL.radius;
      });
    },
    touches(body, t) {
      if (!overlapsY(body, 0, 2 * BARREL.radius)) return null;
      return barrelsAt(t, tr, spawns).some((b) => touching(body.x, body.s, b)) ? "barrel" : null;
    },
    respawnX(s, t) {
      // the lane whose next barrel reaches a body standing at s latest (within 3 s)
      let best = 1, latest = -1;
      for (const lane of [1, 0, 2]) {
        let hit = 180;
        for (let dt = 0; dt < 180 && hit === 180; dt += 2) {
          if (barrelsAt(t + dt, tr, spawns).some((b) => b.lane === lane && touching(BARREL.lanes[lane], s, b))) hit = dt;
        }
        if (hit > latest) [best, latest] = [lane, hit];
      }
      return BARREL.lanes[best];
    },
    state: (t) => ({
      barrels: barrelsAt(t, tr, spawns).map((b) => ({ lane: b.lane, s: Math.round(b.s * 1e6) / 1e6, v: Math.round(b.v * 1e4) / 1e4 })),
    }),
  };
}

export default courseTask({
  id: "r3_barrels",
  title: "R3 Barrels",
  description: "Reflex, medium. Red barrels roll down the whole corridor toward you in three lanes, at random; dodge them or jump over them. They are fastest near the goal.",
  sectionLength: 6,
  build: () => emptySection(),
  hazard,
});

