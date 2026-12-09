// The live clock (R3): runs the episode at a fixed 60 ticks per second of wall time and never
// waits for anyone. If the browser falls behind (busy or throttled tab), it catches up by
// simulating the missed ticks at once and logs a "lag" event; inputs still take effect at
// exact ticks, so the episode stays replayable.

import { TICK_HZ } from "./constants.ts";
import { type Episode } from "./episode.ts";

export class LiveClock {
  /** Called after every batch of ticks (e.g. to update a HUD). */
  onAdvance: (() => void) | null = null;

  private t0 = 0;
  private running = false;
  private lagging = false;
  private timer: ReturnType<typeof setTimeout> | null = null;

  private readonly episode: Episode;
  private readonly speed: number;
  private readonly now: () => number;

  constructor(episode: Episode, speed = 1, now: () => number = () => performance.now()) {
    this.episode = episode;
    this.speed = speed;
    this.now = now;
  }

  start(): void {
    this.t0 = this.now();
    this.episode.log.startClock();
    this.running = true;
    this.loop();
  }

  stop(): void {
    this.running = false;
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
  }

  /** The tick the world should be at now. */
  targetTick(): number {
    return Math.floor(((this.now() - this.t0) / 1000) * TICK_HZ * this.speed);
  }

  /** Bring the episode up to the wall clock (also called before a frame is taken). */
  catchUp(): void {
    const ep = this.episode;
    const target = this.targetTick();
    const behind = target - ep.tick;
    if (behind > TICK_HZ && !this.lagging) {
      this.lagging = true;
      ep.log.push(ep.tick, "lag", { behind_ticks: behind });
    } else if (behind <= 1) {
      this.lagging = false;
    }
    while (ep.tick < target && !ep.end) ep.step();
  }

  private loop = (): void => {
    if (!this.running) return;
    this.catchUp();
    this.onAdvance?.();
    if (this.episode.end) {
      this.running = false;
      return;
    }
    this.timer = setTimeout(this.loop, 1);
  };
}
