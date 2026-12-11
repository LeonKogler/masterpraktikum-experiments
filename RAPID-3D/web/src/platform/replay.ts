// Replay an episode from its log, without a clock and without rendering: the logged
// "input" events give the input of every tick. Same seed + same inputs must give the same
// episode (R5); tests check that the replayed end state equals the logged one.

import { Episode } from "./episode.ts";
import { type InputSource, type TickInput } from "./input.ts";
import { EventLog, type LogEvent } from "./log.ts";
import { type TaskSpec } from "./task.ts";

class LoggedInputs implements InputSource {
  private byTick = new Map<number, LogEvent>();
  private keys: ReadonlySet<string> = new Set();

  constructor(events: readonly LogEvent[]) {
    for (const e of events) if (e.type === "input") this.byTick.set(e.tick, e);
  }

  next(tick: number): TickInput {
    const e = this.byTick.get(tick);
    if (!e) return { keys: this.keys, yaw: 0, pitch: 0 };
    this.keys = new Set(e.keys as string[]);
    return { keys: this.keys, yaw: e.yaw as number, pitch: e.pitch as number, pressed: new Set((e.pressed as string[] | undefined) ?? []) };
  }
}

export interface ReplayResult {
  episode: Episode;
  /** The episode_end event of the original log, if any. */
  original: LogEvent | undefined;
}

/** Re-simulate a logged episode up to the tick at which it ended. */
export function replay(task: TaskSpec, events: readonly LogEvent[]): ReplayResult {
  const start = events.find((e) => e.type === "episode_start");
  if (!start) throw new Error("log has no episode_start");
  if (start.task !== task.id) throw new Error(`log is for task ${String(start.task)}, not ${task.id}`);
  const original = events.find((e) => e.type === "episode_end");
  const lastTick = original ? original.tick : Math.max(...events.map((e) => e.tick));
  const ep = new Episode(
    { task, seed: start.seed as number, mode: "replay" },
    new LoggedInputs(events),
    new EventLog(() => 0),
  );
  while (!ep.end && ep.tick < lastTick) ep.step();
  if (!ep.end && original?.reason === "aborted") ep.abort();
  return { episode: ep, original };
}

/** Re-simulates a logged episode up to any tick, for scrubbing through it. Seeking forward
 *  steps on from the current tick; seeking back starts again from tick 0 (cheap: a tick is
 *  a few microseconds of simulation). */
export class Replayer {
  readonly endTick: number;
  private readonly task: TaskSpec;
  private readonly events: readonly LogEvent[];
  private readonly seed: number;
  private ep: Episode;

  constructor(task: TaskSpec, events: readonly LogEvent[]) {
    const start = events.find((e) => e.type === "episode_start");
    if (!start) throw new Error("log has no episode_start");
    this.task = task;
    this.events = events;
    this.seed = start.seed as number;
    const end = events.find((e) => e.type === "episode_end");
    this.endTick = end ? end.tick : Math.max(...events.map((e) => e.tick));
    this.ep = this.fresh();
  }

  private fresh(): Episode {
    return new Episode({ task: this.task, seed: this.seed, mode: "replay" }, new LoggedInputs(this.events), new EventLog(() => 0));
  }

  /** The episode as it was after `tick`. */
  seek(tick: number): Episode {
    const t = Math.max(0, Math.min(tick, this.endTick));
    if (t < this.ep.tick) this.ep = this.fresh();
    while (this.ep.tick < t && !this.ep.end) this.ep.step();
    return this.ep;
  }
}
