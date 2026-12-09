// What the episode view reads from a log: calls (thinking, acting), held keys, turns, pending.
import assert from "node:assert/strict";
import { test } from "node:test";
import { type Ev, parseEpisode } from "../src/app/episode_data.ts";

let i = 0;
const ev = (tick: number, type: string, data: Record<string, unknown> = {}): Ev => ({ i: i++, tick, wall_ms: 0, type, ...data });
const call = (tick: number, frame_id: number, frame_tick: number, valid = true) =>
  ev(tick, "agent", { event: { type: "model_call", frame_id, frame_tick, valid, latency_s: 1, answer: '{"actions": [["w", 500]]}' } });

const LOG: Ev[] = [
  ev(0, "episode_start", { task: "test_room", seed: 1 }),
  ev(0, "agent", { event: { type: "agent_config", model: "m", budget_ms: 1000, mode: "sync" } }),
  ev(0, "frame", { frame_id: 0 }),
  call(60, 0, 0),
  ev(61, "input", { keys: ["w"], yaw: 30, pitch: 0 }),
  ev(91, "input", { keys: [], yaw: 0, pitch: 0 }),
  ev(92, "frame", { frame_id: 1 }),
  call(150, 1, 92, false),
  ev(151, "frame", { frame_id: 2 }),
  ev(151, "input", { keys: ["w", "d"], yaw: 0, pitch: 0 }),
  ev(170, "input", { keys: ["w", "d"], yaw: -5, pitch: 0 }),
  ev(181, "input", { keys: [], yaw: 0, pitch: 0 }),
  ev(181, "frame", { frame_id: 3 }),
  ev(181, "frame", { frame_id: 4 }),
  ev(300, "episode_end", { reason: "time_limit", tick: 300 }),
];

test("calls: thinking from frame to answer, acting until the next frame", () => {
  const p = parseEpisode(LOG);
  assert.equal(p.endTick, 300);
  assert.deepEqual(p.calls.map((c) => [c.n, c.frameTick, c.answerTick, c.actUntil, c.ev.valid]), [
    [1, 0, 60, 92, true],
    [2, 92, 150, 151, false],
  ]);
  assert.equal(p.config?.budget_ms, 1000);
});

test("held keys merge while the same keys stay held; turns are listed", () => {
  const p = parseEpisode(LOG);
  assert.deepEqual(p.segments.map((g) => [g.from, g.to, g.keys.join("+")]), [[61, 91, "w"], [151, 181, "w+d"]]);
  assert.deepEqual(p.turns.map((t) => [t.tick, t.yaw]), [[61, 30], [170, -5]]);
});

test("only the newest unanswered frame counts as pending at the end", () => {
  const p = parseEpisode(LOG);
  assert.deepEqual(p.pending, [[4, 181]]);
});
