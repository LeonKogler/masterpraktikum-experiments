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
    return { keys: this.keys, yaw: e.yaw as number, pitch: e.pitch as number };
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
