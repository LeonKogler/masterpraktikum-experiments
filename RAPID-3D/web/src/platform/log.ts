// One tick-stamped log per episode (R7). Every event carries the tick at which it happened
// and the wall-clock ms since the episode started. All metrics are meant to be computed from
// this log alone.
//
// Event types written by the platform:
//   episode_start  task, seed, mode, speed, platform version, frame size, tick rate
//   input          keys held from this tick on, the turn applied in this tick and the press
//                  keys pressed in it (written only when the keys change, a turn happens or
//                  a press key is pressed)
//   act            an agent's act: keys, turn, the tick it arrived in and the tick it applies
//   frame          a frame was sent to the agent (frame id, tick)
//   state          ground-truth task state, every 60 ticks
//   death          the task restarted from its seed; the clock kept running
//   hit            the player touched a hazard and went back to its last respawn point
//                  (hazard, section, ...; hits so far)
//   milestone      milestone k was reached for the first time
//   lag            the browser fell behind the wall clock by more than one second
//   agent          an event the agent harness asked to log (e.g. a model call)
//   episode_end    reason (success | time_limit | aborted), final state

export interface LogEvent {
  /** Running number of the event. */
  i: number;
  tick: number;
  /** Wall-clock ms since the episode started (performance.now based). */
  wall_ms: number;
  type: string;
  [k: string]: unknown;
}

export class EventLog {
  readonly events: LogEvent[] = [];
  private t0: number;
  private now: () => number;

  constructor(now: () => number = () => performance.now()) {
    this.now = now;
    this.t0 = now();
  }

  /** Restart the wall clock (call when the episode starts). */
  startClock(): void {
    this.t0 = this.now();
  }

  wallMs(): number {
    return Math.round((this.now() - this.t0) * 10) / 10;
  }

  push(tick: number, type: string, data: Record<string, unknown> = {}): LogEvent {
    const ev: LogEvent = { i: this.events.length, tick, wall_ms: this.wallMs(), type, ...data };
    this.events.push(ev);
    return ev;
  }
}
