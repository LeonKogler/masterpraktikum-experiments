// The platform side of the agent interface. The page connects to the Python gateway over a
// WebSocket; the gateway sends requests, the page answers and also pushes events.
//
// Requests (gateway -> page) carry an "id"; every answer repeats it and has "ok".
//   {op: "reset",   task, seed, speed?, meta?}  start a new episode at once (clock running);
//                                               a running episode is aborted first
//   {op: "observe", sample?}                    take a frame now; sample: true marks a frame
//                                               taken in the background for later use (logged
//                                               with sample: true; the gateway does not save it
//                                               unless it is sent to the model)
//   {op: "act",     keys, yaw?, pitch?}         hold these keys from the next tick on (until
//                                               the next act) and turn once by yaw, pitch
//   {op: "log",     event}                      add an agent event (e.g. a model call) to the log
//   {op: "abort"}                               end the episode now; only the gateway's runner
//                                               uses it, when an agent crashes
// A request for an episode that has ended is answered {ok: false, ended: true}.
// Pushed events (page -> gateway), without "id":
//   {event: "hello", page_id, platform_version, tasks}   page_id names this tab, so the web app
//                                               can ask the gateway to run a batch on it
//   {event: "episode_end", end, log}            the whole log of the episode
//
// Frames are tagged with their tick and game time; the harness turns those into ages.
// The page never tells the agent anything about the world state.

import { LiveClock } from "./clock.ts";
import { FRAME_HEIGHT, FRAME_WIDTH, PLATFORM_VERSION, TICK_HZ, VERTICAL_FOV_DEG, msOfTick } from "./constants.ts";
import { Episode } from "./episode.ts";
import { HeldInput } from "./input.ts";
import { type TaskSpec, type TaskWorld } from "./task.ts";

type Msg = Record<string, unknown>;

class Ended extends Error {}

export interface SessionHooks {
  /** Render the world now and return a base64 PNG. */
  capture(world: TaskWorld): string;
  /** Send one JSON message to the gateway. */
  send(msg: Msg): void;
  /** Called when a new episode starts or ends (for the live view). */
  onEpisode?(episode: Episode | null): void;
  /** Clock for wall time; performance.now by default. */
  now?: () => number;
  /** Id of this page, sent in hello. */
  pageId?: string;
}

const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

export class AgentSession {
  episode: Episode | null = null;
  private clock: LiveClock | null = null;
  private input: HeldInput | null = null;
  private frameId = 0;

  private readonly tasks: ReadonlyMap<string, TaskSpec>;
  private readonly hooks: SessionHooks;

  constructor(tasks: ReadonlyMap<string, TaskSpec>, hooks: SessionHooks) {
    this.tasks = tasks;
    this.hooks = hooks;
  }

  hello(): void {
    this.hooks.send({ event: "hello", page_id: this.hooks.pageId ?? null, platform_version: PLATFORM_VERSION, tasks: [...this.tasks.keys()] });
  }

  /** Handle one message from the gateway. */
  handle(msg: Msg): void {
    const id = msg.id;
    try {
      const out = this.dispatch(msg);
      this.hooks.send({ id, ok: true, ...out });
    } catch (e) {
      const error = e instanceof Error ? e.message : String(e);
      this.hooks.send({ id, ok: false, error, ...(e instanceof Ended ? { ended: true } : {}) });
    }
  }

  /** The running episode, brought up to the current wall time. */
  private running(): { ep: Episode; input: HeldInput } {
    if (!this.episode || !this.input || !this.clock) throw new Error("no episode; send reset first");
    this.clock.catchUp();
    if (this.episode.end) throw new Ended(`episode ended: ${this.episode.end.reason}`);
    return { ep: this.episode, input: this.input };
  }

  private dispatch(msg: Msg): Msg {
    switch (msg.op) {
      case "reset":
        return this.reset(msg);
      case "observe": {
        const { ep } = this.running();
        const tick = ep.tick;
        const png = this.hooks.capture(ep.world);
        const frame_id = this.frameId++;
        ep.log.push(tick, "frame", msg.sample === true ? { frame_id, sample: true } : { frame_id });
        return { frame_id, tick, time_ms: msOfTick(tick), png_b64: png };
      }
      case "act": {
        const { ep, input } = this.running();
        const keys = msg.keys ?? [];
        const yaw = msg.yaw ?? 0;
        const pitch = msg.pitch ?? 0;
        if (!Array.isArray(keys) || !keys.every((k) => typeof k === "string")) {
          throw new Error(`keys must be a list of key names, got ${JSON.stringify(keys)}`);
        }
        const unknown = keys.filter((k) => !(k in ep.task.keys));
        if (unknown.length) {
          throw new Error(`unknown key ${JSON.stringify(unknown)}; this task has ${Object.keys(ep.task.keys).join(", ")}`);
        }
        if (!isNum(yaw) || !isNum(pitch)) throw new Error("yaw and pitch must be numbers (degrees)");
        input.set(keys as string[], yaw, pitch);
        const tick = ep.tick;
        ep.log.push(tick, "act", { keys: [...new Set(keys as string[])].sort(), yaw, pitch, applies_tick: tick + 1 });
        return { tick, applies_tick: tick + 1 };
      }
      case "log": {
        const { ep } = this.running();
        ep.log.push(ep.tick, "agent", { event: msg.event });
        return { tick: ep.tick };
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

    const input = new HeldInput();
    const now = this.hooks.now ?? (() => performance.now());
    const ep = new Episode({ task, seed, mode: "agent", speed, meta: (msg.meta as Msg | undefined) ?? {} }, input);
    ep.onEnd = (end) => {
      this.hooks.send({ event: "episode_end", end, log: ep.log.events });
      this.hooks.onEpisode?.(null);
    };
    const clock = new LiveClock(ep, speed, now);
    this.episode = ep;
    this.input = input;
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
      tick: ep.tick,
    };
  }

  /** Stop the clock of the current episode (aborting it if it still runs). */
  stop(): void {
    this.episode?.abort();
    this.clock?.stop();
    this.episode = null;
    this.input = null;
    this.clock = null;
  }
}
