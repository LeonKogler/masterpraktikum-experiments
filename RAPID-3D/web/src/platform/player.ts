// A first-person walker that tasks can reuse: w/s forward/back, a/d sideways, turns in
// degrees. Movement is kinematic and deterministic; collision is left to the task through
// a `limit` callback (e.g. clamp to the room).
//
// Jumping and falling (stepVertical) are optional: a task that never calls it keeps the
// player on the floor at height 0, as the E0 test room does.
// - A jump starts when the jump key is pressed (TickInput.pressed) while the player stands
//   on something. A press in the air is kept for JUMP_BUFFER_TICKS and jumps on landing, so
//   an action list of two jumps in a row works even if the second press comes a few ticks
//   before the landing.
// - Vertical speed and height are stepped once per tick (semi-implicit Euler); with the
//   defaults the jump peaks at about 1.0 m and lasts about 0.92 s. Moving with the keys works
//   in the air as on the ground.
// - The player stands if the ground under its centre point is at its feet; it falls when
//   the ground drops away (it walked off an edge, or a platform moved away).

import { TICK_HZ } from "./constants.ts";
import { type TickInput } from "./input.ts";
import { type CameraPose } from "./task.ts";

const DEG = Math.PI / 180;
export const JUMP_BUFFER_TICKS = 9;
/** Heights within this of the ground count as standing on it (float noise). */
const EPS = 1e-6;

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
  /** m/s upwards at the start of a jump */
  jumpSpeed?: number;
  /** m/s^2 */
  gravity?: number;
}

export class Player {
  x: number;
  z: number;
  yaw: number;
  pitch: number;
  eyeHeight: number;
  speed: number;
  radius: number;
  /** Height of the feet; 0 is the floor. */
  y = 0;
  /** Vertical speed, m/s. */
  vy = 0;
  grounded = true;
  /** Ticks a jump press is still waiting for the landing. */
  jumpBuffer = 0;
  jumpSpeed: number;
  gravity: number;

  constructor(o: PlayerOptions) {
    this.x = o.x;
    this.z = o.z;
    this.yaw = o.yaw;
    this.pitch = o.pitch ?? 0;
    this.eyeHeight = o.eyeHeight ?? 1.6;
    this.speed = o.speed ?? 2.0;
    this.radius = o.radius ?? 0.3;
    this.jumpSpeed = o.jumpSpeed ?? 4.5;
    this.gravity = o.gravity ?? 9.81;
  }

  /** An independent copy (for planners that try inputs on a copy of the world). */
  clone(): Player {
    const p = new Player({ x: this.x, z: this.z, yaw: this.yaw, pitch: this.pitch, eyeHeight: this.eyeHeight, speed: this.speed, radius: this.radius, jumpSpeed: this.jumpSpeed, gravity: this.gravity });
    p.y = this.y;
    p.vy = this.vy;
    p.grounded = this.grounded;
    p.jumpBuffer = this.jumpBuffer;
    return p;
  }

  /** One tick of jumping and falling, after step(). `jump`: the jump key was pressed in
   *  this tick. `groundAt(x, z)`: height of the ground under that point. */
  stepVertical(jump: boolean, groundAt: (x: number, z: number) => number): void {
    if (jump) this.jumpBuffer = JUMP_BUFFER_TICKS;
    const g = groundAt(this.x, this.z);
    if (this.grounded) {
      if (g < this.y - EPS) {
        this.grounded = false;          // walked off an edge, or the support moved away
        this.vy = 0;
      } else {
        this.y = g;
      }
    }
    if (this.grounded && this.jumpBuffer > 0) {
      this.grounded = false;
      this.vy = this.jumpSpeed;
      this.jumpBuffer = 0;
    }
    if (!this.grounded) {
      const before = this.y;
      this.vy -= this.gravity / TICK_HZ;
      this.y += this.vy / TICK_HZ;
      if (this.vy <= 0 && this.y <= g && before >= g - EPS) {
        this.y = g;
        this.vy = 0;
        this.grounded = true;
      }
    }
    if (this.jumpBuffer > 0) this.jumpBuffer -= 1;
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
    return { x: this.x, y: this.y + this.eyeHeight, z: this.z, yaw: this.yaw, pitch: this.pitch };
  }
}
