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
  assert.deepEqual(p.calls.map((c) => [c.n, c.frameTick, c.answerTick, c.actFrom, c.actTo]), [
    [1, 0, 60, 60, 92],
    [2, 92, 150, null, null],
  ]);
  assert.equal(p.acting, 32);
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

test("asynchronous agent: acting comes from the chunk events and overlaps thinking", () => {
  const ach = (tick: number, call: number, start_tick: number, planned_ticks: number) =>
    ev(tick, "agent", { event: { type: "chunk", call, start_tick, planned_ticks } });
  const mc = (tick: number, n: number, frame_id: number, frame_tick: number) =>
    ev(tick, "agent", { event: { type: "model_call", call: n, frame_id, frame_tick, valid: true, latency_s: 0.5 } });
  const p = parseEpisode([
    ev(0, "episode_start", { task: "test_room", seed: 1 }),
    ev(0, "frame", { frame_id: 0 }),
    mc(40, 1, 0, 0),
    ach(41, 1, 41, 60),
    ev(70, "frame", { frame_id: 1 }),
    mc(100, 2, 1, 70),
    ach(101, 2, 101, 60),
    ev(130, "frame", { frame_id: 2 }),
    ev(150, "episode_end", { reason: "success", tick: 150 }),
  ]);
  assert.deepEqual(p.calls.map((c) => [c.n, c.frameTick, c.answerTick, c.actFrom, c.actTo]), [
    [1, 0, 40, 41, 101],
    [2, 70, 100, 101, 150],
  ]);
  assert.equal(p.acting, 109);
  assert.deepEqual(p.pending, [[2, 130]]);
});

test("background frames: only those sent to the model count as frames; they never end a turn", () => {
  const log: Ev[] = [
    ev(0, "episode_start", { task: "test_room", seed: 1 }),
    ev(0, "frame", { frame_id: 0, sample: true }),
    ev(20, "frame", { frame_id: 1, sample: true }),
    ev(40, "frame", { frame_id: 2 }),
    ev(90, "agent", { event: { type: "model_call", frame_id: 2, frame_tick: 40, valid: true, images: [0, 2] } }),
    ev(100, "frame", { frame_id: 3, sample: true }),
    ev(140, "frame", { frame_id: 4 }),
    ev(150, "frame", { frame_id: 5, sample: true }),
    ev(300, "episode_end", { reason: "time_limit", tick: 300 }),
  ];
  const p = parseEpisode(log);
  assert.deepEqual([...p.frames.keys()].sort(), [0, 2, 4]);
  assert.equal(p.sampled, 4);
  assert.deepEqual([p.calls[0].actFrom, p.calls[0].actTo], [90, 140], "acting ends at the next look, not at a background frame");
  assert.deepEqual(p.pending, [[4, 140]]);
});
