// A first-person walker that tasks can reuse: w/s forward/back, a/d sideways, turns in
// degrees. Movement is kinematic and deterministic; collision is left to the task through
// a `limit` callback (e.g. clamp to the room).

import { TICK_HZ } from "./constants.ts";
import { type TickInput } from "./input.ts";
import { type CameraPose } from "./task.ts";

const DEG = Math.PI / 180;

export interface PlayerOptions {
  x: number;
  z: number;
  yaw: number;
  pitch?: number;
  eyeHeight?: number;
  /** m/s */
  speed?: number;
  /** m, for the task's collision */
  radius?: number;
}

export class Player {
  x: number;
  z: number;
  yaw: number;
  pitch: number;
  eyeHeight: number;
  speed: number;
  radius: number;

  constructor(o: PlayerOptions) {
    this.x = o.x;
    this.z = o.z;
    this.yaw = o.yaw;
    this.pitch = o.pitch ?? 0;
    this.eyeHeight = o.eyeHeight ?? 1.6;
    this.speed = o.speed ?? 2.0;
    this.radius = o.radius ?? 0.3;
  }

  /** Apply the tick's turn, then walk with the held keys for one tick.
   *  `limit` may correct the new position (collision); it gets and returns [x, z]. */
  step(input: TickInput, limit?: (x: number, z: number) => [number, number]): void {
    this.yaw += input.yaw;
    this.pitch = Math.max(-90, Math.min(90, this.pitch + input.pitch));
    const fx = Math.sin(this.yaw * DEG);
    const fz = -Math.cos(this.yaw * DEG);
    const rx = Math.cos(this.yaw * DEG);
    const rz = Math.sin(this.yaw * DEG);
    let vx = 0;
    let vz = 0;
    const k = input.keys;
    if (k.has("w")) { vx += fx; vz += fz; }
    if (k.has("s")) { vx -= fx; vz -= fz; }
    if (k.has("d")) { vx += rx; vz += rz; }
    if (k.has("a")) { vx -= rx; vz -= rz; }
    const n = Math.hypot(vx, vz);
    if (n === 0) return;
    let x = this.x + (vx / n) * this.speed / TICK_HZ;
    let z = this.z + (vz / n) * this.speed / TICK_HZ;
    if (limit) [x, z] = limit(x, z);
    this.x = x;
    this.z = z;
  }

  pose(): CameraPose {
    return { x: this.x, y: this.eyeHeight, z: this.z, yaw: this.yaw, pitch: this.pitch };
  }
}
