// The data of one agent episode, taken from its log: model calls (thinking and acting), held
// keys, turns, frames. No DOM, so Node tests can use it (test/episode_data.test.ts).

import { type LogEvent } from "../platform/log.ts";

export type Ev = LogEvent & Record<string, unknown>;

export interface Call {
  n: number;
  frameId: number;
  frameTick: number;
  answerTick: number;
  /** Until the next frame was taken (or the episode ended): the time the answer acted. */
  actUntil: number;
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
  const frames = new Map<number, number>();
  for (const e of events) if (e.type === "frame") frames.set(e.frame_id as number, e.tick);
  const frameTicks = [...frames.values()].sort((a, b) => a - b);
  const agentEvents = events.filter((e) => e.type === "agent").map((e) => ({ tick: e.tick, ev: e.event as Record<string, unknown> }));
  const config = agentEvents.find((a) => a.ev.type === "agent_config")?.ev ?? null;
  const calls: Call[] = agentEvents
    .filter((a) => a.ev.type === "model_call")
    .map((a, i) => {
      const next = frameTicks.find((t) => t > a.tick);
      return {
        n: i + 1,
        frameId: a.ev.frame_id as number,
        frameTick: a.ev.frame_tick as number,
        answerTick: a.tick,
        actUntil: next ?? endTick,
        ev: a.ev,
      };
    });
  // the frame the agent was still thinking about when the episode ended (the newest frame, if
  // no call answered it; an older unanswered frame was taken again because it was too early)
  const answered = new Set(calls.map((c) => c.frameId));
  const newest = [...frames].sort((a, b) => b[1] - a[1] || b[0] - a[0])[0];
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
  return {
    start: events.find((e) => e.type === "episode_start"),
    end,
    endTick,
    frames,
    config,
    calls,
    pending,
    segments,
    turns,
    lags: events.filter((e) => e.type === "lag").map((e) => e.tick),
    deaths: events.filter((e) => e.type === "death").map((e) => e.tick),
    acts: events.filter((e) => e.type === "act"),
  };
}

export type Parsed = ReturnType<typeof parseEpisode>;

