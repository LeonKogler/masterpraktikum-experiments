// The platform side of the agent interface. The page connects to the Python gateway over a
// WebSocket; the gateway sends requests, the page answers and also pushes events.
//
// Requests (gateway -> page) carry an "id"; every answer repeats it and has "ok".
//   {op: "reset",   task, seed, speed?, meta?}  start a new episode at once (clock running)
//   {op: "observe"}                             take a frame now
//   {op: "act",     actions}                    replace the running action list
//   {op: "log",     event}                      add an agent event (e.g. a model call) to the log
//   {op: "status"}                              tick, whether a list is running, deaths, end
//   {op: "abort"}                               end the episode now
// Pushed events (page -> gateway), without "id":
//   {event: "hello", platform_version, tasks}
//   {event: "actions_done", tick}               the running list has run out
//   {event: "death", tick, deaths}
//   {event: "episode_end", end, log}           the whole log of the episode
//
// Frames are tagged with their tick and game time; the harness turns those into ages.
// An invalid action list is logged as invalid and executed as no action: the running list is
// dropped, so nothing is pressed until the next valid list.
// The page never tells the agent anything about the world state.

import { checkActions } from "./actions.ts";
import { LiveClock } from "./clock.ts";
import { FRAME_HEIGHT, FRAME_WIDTH, MAX_ACTIONS, PLATFORM_VERSION, TICK_HZ, VERTICAL_FOV_DEG, msOfTick } from "./constants.ts";
import { Episode } from "./episode.ts";
import { Executor } from "./executor.ts";
import { type TaskSpec, type TaskWorld } from "./task.ts";

type Msg = Record<string, unknown>;

export interface SessionHooks {
  /** Render the world now and return a base64 PNG. */
  capture(world: TaskWorld): string;
  /** Send one JSON message to the gateway. */
  send(msg: Msg): void;
  /** Called when a new episode starts or ends (for the live view). */
  onEpisode?(episode: Episode | null): void;
  /** Clock for wall time; performance.now by default. */
  now?: () => number;
}

export class AgentSession {
  episode: Episode | null = null;
  private clock: LiveClock | null = null;
  private executor: Executor | null = null;
  private frameId = 0;

  private readonly tasks: ReadonlyMap<string, TaskSpec>;
  private readonly hooks: SessionHooks;

  constructor(tasks: ReadonlyMap<string, TaskSpec>, hooks: SessionHooks) {
    this.tasks = tasks;
    this.hooks = hooks;
  }

  hello(): void {
    this.hooks.send({ event: "hello", platform_version: PLATFORM_VERSION, tasks: [...this.tasks.keys()] });
  }

  /** Handle one message from the gateway. */
  handle(msg: Msg): void {
    const id = msg.id;
    try {
      const out = this.dispatch(msg);
      this.hooks.send({ id, ok: true, ...out });
    } catch (e) {
      this.hooks.send({ id, ok: false, error: e instanceof Error ? e.message : String(e) });
    }
  }

  private running(): { ep: Episode; ex: Executor; clock: LiveClock } {
    if (!this.episode || !this.executor || !this.clock || this.episode.end) {
      throw new Error("no running episode; send reset first");
    }
    return { ep: this.episode, ex: this.executor, clock: this.clock };
  }

  private dispatch(msg: Msg): Msg {
    switch (msg.op) {
      case "reset":
        return this.reset(msg);
      case "observe": {
        const { ep, clock } = this.running();
        clock.catchUp();
        if (ep.end) throw new Error("episode ended");
        const tick = ep.tick;
        const png = this.hooks.capture(ep.world);
        const frame_id = this.frameId++;
        ep.log.push(tick, "frame", { frame_id });
        return { frame_id, tick, time_ms: msOfTick(tick), png_b64: png };
      }
      case "act": {
        const { ep, ex, clock } = this.running();
        clock.catchUp();
        const check = checkActions(msg.actions, Object.keys(ep.task.keys));
        const received = ep.tick;
        const applies = received + 1;
        let ends: number | null = null;
        if (check.ok) {
          ends = applies + ex.submit(check.actions) - 1;
        } else {
          ex.clear();
        }
        ep.log.push(received, "actions", {
          actions: msg.actions,
          valid: check.ok,
          error: check.ok ? null : check.error,
          received_tick: received,
          applies_tick: applies,
          ends_tick: ends,
        });
        return { valid: check.ok, error: check.ok ? null : check.error, received_tick: received, applies_tick: applies, ends_tick: ends };
      }
      case "log": {
        const { ep } = this.running();
        ep.log.push(ep.tick, "agent", { event: msg.event });
        return { tick: ep.tick };
      }
      case "status": {
        const ep = this.episode;
        if (!ep) return { episode: null };
        return {
          tick: ep.tick,
          time_ms: ep.timeMs,
          busy: this.executor?.busy ?? false,
          deaths: ep.deaths,
          end: ep.end,
        };
      }
      case "abort": {
        this.episode?.abort();
        return {};
      }
      default:
        throw new Error(`unknown op ${String(msg.op)}`);
    }
  }

  private reset(msg: Msg): Msg {
    const task = this.tasks.get(String(msg.task));
    if (!task) throw new Error(`unknown task ${String(msg.task)}; known: ${[...this.tasks.keys()].join(", ")}`);
    const seed = Number(msg.seed ?? 0);
    if (!Number.isInteger(seed)) throw new Error("seed must be an integer");
    const speed = Number(msg.speed ?? 1);
    if (!(speed > 0)) throw new Error("speed must be positive");
    this.stop();

    const ex = new Executor();
    const now = this.hooks.now ?? (() => performance.now());
    const ep = new Episode(
      { task, seed, mode: "agent", speed, meta: (msg.meta as Msg | undefined) ?? {} },
      ex,
      undefined,
    );
    ex.onListDone = (tick) => {
      ep.log.push(tick, "actions_done");
      this.hooks.send({ event: "actions_done", tick });
    };
    ep.onDeath = (tick) => this.hooks.send({ event: "death", tick, deaths: ep.deaths });
    ep.onEnd = (end) => {
      this.hooks.send({ event: "episode_end", end, log: ep.log.events });
      this.hooks.onEpisode?.(null);
    };
    const clock = new LiveClock(ep, speed, now);
    this.episode = ep;
    this.executor = ex;
    this.clock = clock;
    this.frameId = 0;
    this.hooks.onEpisode?.(ep);
    clock.start();
    return {
      task: {
        id: task.id,
        title: task.title,
        category: task.category,
        sentence: task.sentence,
        keys: task.keys,
        time_limit_s: task.timeLimitS,
      },
      seed,
      speed,
      tick_hz: TICK_HZ,
      frame: { width: FRAME_WIDTH, height: FRAME_HEIGHT, vertical_fov_deg: VERTICAL_FOV_DEG },
      max_actions: MAX_ACTIONS,
      tick: ep.tick,
    };
  }

  /** Stop the clock of the current episode (aborting it if it still runs). */
  stop(): void {
    this.episode?.abort();
    this.clock?.stop();
    this.episode = null;
    this.executor = null;
    this.clock = null;
  }
}
