// An episode: one agent (or player) plays one task with one seed, from reset until success
// or the time limit. After a death the task restarts from its seed while the clock keeps
// running (proposal, "Terms"). Tasks with respawn points report hits instead: the world puts
// the player back itself and keeps its progress; the episode counts and logs the hits and
// the milestones reached.
//
// This class only simulates, tick by tick; it knows nothing about wall-clock time or
// rendering. LiveClock (clock.ts) drives it in real time; replay.ts drives it from a log.

import { FRAME_HEIGHT, FRAME_WIDTH, PLATFORM_VERSION, TICK_HZ, VERTICAL_FOV_DEG, msOfTick } from "./constants.ts";
import { type InputSource, type LoggedInput, sameKeys, toLogged } from "./input.ts";
import { EventLog } from "./log.ts";
import { type TaskSpec, type TaskWorld } from "./task.ts";

export type Mode = "human" | "agent" | "replay";
export type EndReason = "success" | "time_limit" | "aborted";

export interface EpisodeOptions {
  task: TaskSpec;
  seed: number;
  mode: Mode;
  /** World-speed multiplier (1 in all experiments). Only the live clock uses it. */
  speed?: number;
  /** Anything else worth recording in episode_start (participant id, settings, ...). */
  meta?: Record<string, unknown>;
}

export interface EpisodeEnd {
  reason: EndReason;
  tick: number;
  time_ms: number;
  success: boolean;
  deaths: number;
  hits: number;
  /** Milestones reached and the task's number of milestones (0 if it has none). */
  milestones: number;
  milestones_total: number;
  /** milestones / milestones_total, or null for a task without milestones. */
  progress: number | null;
}

const STATE_EVERY = TICK_HZ;

export class Episode {
  readonly task: TaskSpec;
  readonly seed: number;
  readonly limitTicks: number;
  readonly log: EventLog;
  world: TaskWorld;
  tick = 0;
  deaths = 0;
  hits = 0;
  milestones = 0;
  end: EpisodeEnd | null = null;
  onDeath: ((tick: number) => void) | null = null;
  onHit: ((tick: number) => void) | null = null;
  onEnd: ((end: EpisodeEnd) => void) | null = null;

  private input: InputSource;
  private lastKeys: ReadonlySet<string> = new Set();
  private readonly pressKeys: ReadonlySet<string>;

  constructor(opts: EpisodeOptions, input: InputSource, log: EventLog = new EventLog()) {
    this.task = opts.task;
    this.seed = opts.seed;
    this.input = input;
    this.log = log;
    this.limitTicks = Math.round(opts.task.timeLimitS * TICK_HZ);
    this.pressKeys = new Set(opts.task.pressKeys ?? []);
    this.world = opts.task.create(opts.seed);
    this.log.push(0, "episode_start", {
      task: opts.task.id,
      category: opts.task.category,
      seed: opts.seed,
      mode: opts.mode,
      speed: opts.speed ?? 1,
      time_limit_s: opts.task.timeLimitS,
      tick_hz: TICK_HZ,
      frame: { width: FRAME_WIDTH, height: FRAME_HEIGHT, vertical_fov_deg: VERTICAL_FOV_DEG },
      platform_version: PLATFORM_VERSION,
      sentence: opts.task.sentence,
      keys: opts.task.keys,
      milestones_total: opts.task.milestones ?? 0,
      ...opts.meta,
    });
    this.log.push(0, "state", { state: this.world.state() });
  }

  get timeMs(): number {
    return msOfTick(this.tick);
  }

  /** Simulate one tick: ask the input source for this tick's input, step the world, check
   *  the outcome and the time limit. */
  step(): void {
    if (this.end) return;
    const t = this.tick + 1;
    const raw = this.input.next(t);
    const pressed = new Set([...(raw.pressed ?? [])].filter((k) => this.pressKeys.has(k)));
    const input = { keys: raw.keys, yaw: raw.yaw, pitch: raw.pitch, pressed };
    if (input.yaw !== 0 || input.pitch !== 0 || pressed.size || !sameKeys(input.keys, this.lastKeys)) {
      const logged: LoggedInput = toLogged(input);
      this.log.push(t, "input", { ...logged });
      this.lastKeys = input.keys;
    }
    this.world.step(input, t);
    this.tick = t;
    for (const ev of this.world.events?.() ?? []) {
      if (ev.type === "hit") {
        this.hits += 1;
        this.log.push(t, "hit", { ...ev, hits: this.hits });
        this.onHit?.(t);
      } else if (ev.type === "milestone") {
        this.milestones = Math.max(this.milestones, ev.k);
        this.log.push(t, "milestone", { ...ev });
      }
    }
    const outcome = this.world.outcome();
    if (outcome === "success") {
      this.finish("success");
      return;
    }
    if (outcome === "death") {
      this.deaths += 1;
      this.log.push(t, "death", { state: this.world.state(), deaths: this.deaths });
      this.world = this.task.create(this.seed);
      this.onDeath?.(t);
    }
    if (t >= this.limitTicks) {
      this.finish("time_limit");
      return;
    }
    if (t % STATE_EVERY === 0) this.log.push(t, "state", { state: this.world.state() });
  }

  abort(): void {
    if (!this.end) this.finish("aborted");
  }

  private finish(reason: EndReason): void {
    this.end = {
      reason,
      tick: this.tick,
      time_ms: msOfTick(this.tick),
      success: reason === "success",
      deaths: this.deaths,
      hits: this.hits,
      milestones: this.milestones,
      milestones_total: this.task.milestones ?? 0,
      progress: this.task.milestones ? this.milestones / this.task.milestones : null,
    };
    this.log.push(this.tick, "episode_end", { ...this.end, state: this.world.state() });
    this.onEnd?.(this.end);
  }
}
