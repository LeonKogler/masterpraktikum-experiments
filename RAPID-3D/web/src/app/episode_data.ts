// The data of one agent episode, taken from its log: model calls (thinking and acting), held
// keys, turns, frames. No DOM, so Node tests can use it (test/episode_data.test.ts).

import { type LogEvent } from "../platform/log.ts";

export type Ev = LogEvent & Record<string, unknown>;

export interface Call {
  n: number;
  frameId: number;
  frameTick: number;
  answerTick: number;
  /** When the answer's actions ran (null for an invalid answer, or if they never started).
   *  From the agent's "chunk" events if it logs them (asynchronous agent); otherwise from the
   *  answer until the next frame (synchronous agent: it looks again when its actions end). */
  actFrom: number | null;
  actTo: number | null;
  ev: Record<string, unknown>;
}

export interface Segment {
  from: number;
  to: number;
  keys: string[];
}

export function parseEpisode(events: Ev[]) {
  const end = events.find((e) => e.type === "episode_end");
  const endTick = end ? end.tick : Math.max(...events.map((e) => e.tick));
  const agentEvents = events.filter((e) => e.type === "agent").map((e) => ({ tick: e.tick, ev: e.event as Record<string, unknown> }));
  // frames the agent looked at: all frames except those taken in the background (sample: true)
  // that were never sent to the model; only the others are saved in frames/
  const sentImages = new Set(agentEvents.flatMap((a) => (a.ev.type === "model_call" ? (a.ev.images as number[] | undefined) ?? [] : [])));
  const frames = new Map<number, number>();
  const looks = new Map<number, number>();       // the frames each call was made on
  let sampled = 0;
  for (const e of events) {
    if (e.type !== "frame") continue;
    if (e.sample) sampled += 1;
    else looks.set(e.frame_id as number, e.tick);
    if (!e.sample || sentImages.has(e.frame_id as number)) frames.set(e.frame_id as number, e.tick);
  }
  const frameTicks = [...looks.values()].sort((a, b) => a - b);
  const config = agentEvents.find((a) => a.ev.type === "agent_config")?.ev ?? null;
  const chunks = agentEvents.filter((a) => a.ev.type === "chunk").map((a) => a.ev as { call: number; start_tick: number; planned_ticks: number });
  const chunkStarts = chunks.map((c) => c.start_tick).sort((a, b) => a - b);
  const calls: Call[] = agentEvents
    .filter((a) => a.ev.type === "model_call")
    .map((a, i) => {
      const n = (a.ev.call as number | undefined) ?? i + 1;
      let actFrom: number | null = null;
      let actTo: number | null = null;
      if (chunks.length) {
        const ch = chunks.find((c) => c.call === n);
        if (ch) {
          const next = chunkStarts.find((t) => t > ch.start_tick);
          actFrom = ch.start_tick;
          actTo = Math.min(ch.start_tick + ch.planned_ticks, next ?? Infinity, endTick);
        }
      } else if (a.ev.valid) {
        actFrom = a.tick;
        actTo = frameTicks.find((t) => t > a.tick) ?? endTick;
      }
      return { n, frameId: a.ev.frame_id as number, frameTick: a.ev.frame_tick as number, answerTick: a.tick, actFrom, actTo, ev: a.ev };
    });
  // the frame the agent was still thinking about when the episode ended (the newest frame, if
  // no call answered it; an older unanswered frame was taken again because it was too early)
  const answered = new Set(calls.map((c) => c.frameId));
  const newest = [...looks].sort((a, b) => b[1] - a[1] || b[0] - a[0])[0];
  const pending: [number, number][] =
    calls.length && newest && !answered.has(newest[0]) && newest[1] >= calls[calls.length - 1].answerTick ? [newest] : [];

  const segments: Segment[] = [];
  const turns: { tick: number; yaw: number; pitch: number }[] = [];
  let cur: Segment | null = null;
  for (const e of events) {
    if (e.type !== "input") continue;
    const keys = e.keys as string[];
    if ((e.yaw as number) !== 0 || (e.pitch as number) !== 0) turns.push({ tick: e.tick, yaw: e.yaw as number, pitch: e.pitch as number });
    if (cur && cur.keys.join("+") === keys.join("+")) continue;
    if (cur) cur.to = e.tick;
    cur = keys.length ? { from: e.tick, to: endTick, keys } : null;
    if (cur) segments.push(cur);
  }
  // share of the time in which an answer's actions were running
  const spans = calls.filter((c) => c.actFrom !== null).map((c) => [c.actFrom!, c.actTo!] as const).sort((a, b) => a[0] - b[0]);
  let acting = 0;
  let reach = 0;
  for (const [a, b] of spans) {
    if (b > reach) acting += b - Math.max(a, reach);
    reach = Math.max(reach, b);
  }
  return {
    acting,
    start: events.find((e) => e.type === "episode_start"),
    end,
    endTick,
    frames,
    sampled,
    config,
    calls,
    pending,
    segments,
    turns,
    lags: events.filter((e) => e.type === "lag").map((e) => e.tick),
    deaths: events.filter((e) => e.type === "death").map((e) => e.tick),
    hits: events.filter((e) => e.type === "hit").map((e) => ({ tick: e.tick, hazard: String(e.hazard), section: e.section as number | undefined })),
    milestones: events.filter((e) => e.type === "milestone").map((e) => ({ tick: e.tick, k: e.k as number })),
    milestonesTotal: (events.find((e) => e.type === "episode_start")?.milestones_total as number | undefined) ?? 0,
    acts: events.filter((e) => e.type === "act"),
  };
}

export type Parsed = ReturnType<typeof parseEpisode>;

