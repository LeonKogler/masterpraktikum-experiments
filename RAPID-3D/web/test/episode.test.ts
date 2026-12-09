// Episodes: time limit, success, determinism (R5) and replay from the log (R7).
import assert from "node:assert/strict";
import { test } from "node:test";
import { LiveClock } from "../src/platform/clock.ts";
import { Episode } from "../src/platform/episode.ts";
import { HeldInput } from "../src/platform/input.ts";
import { EventLog } from "../src/platform/log.ts";
import { replay } from "../src/platform/replay.ts";
import testRoom from "../src/tasks/test_room/task.ts";

type Act = { keys: string[]; yaw?: number; pitch?: number };

/** A scripted agent that acts at fixed ticks, as the gateway's act does. */
function scripted(plan: Record<number, Act>) {
  const input = new HeldInput();
  const ep = new Episode({ task: testRoom, seed: 3, mode: "agent" }, input, new EventLog(() => 0));
  while (!ep.end) {
    const a = plan[ep.tick];
    if (a) input.set(a.keys, a.yaw ?? 0, a.pitch ?? 0);
    ep.step();
  }
  return ep;
}

// from (-2.5, 2.5) the goal centre (2, -2) is at yaw 45 degrees, 6.36 m away
const TO_GOAL: Record<number, Act> = { 0: { keys: ["w"], yaw: 75 } };

test("walking to the green field ends the episode with success", () => {
  const ep = scripted(TO_GOAL);
  assert.equal(ep.end?.reason, "success");
  assert.ok(ep.end!.tick < 300, `tick ${ep.end!.tick}`);
  assert.equal((ep.world.state() as { in_goal: boolean }).in_goal, true);
});

test("an episode without success ends at the time limit (30 s = 1800 ticks)", () => {
  const ep = scripted({ 0: { keys: ["w"], yaw: -90 }, 60: { keys: [] } });
  assert.equal(ep.end?.reason, "time_limit");
  assert.equal(ep.end?.tick, 1800);
});

test("the same seed and inputs give the same episode", () => {
  const a = scripted(TO_GOAL), b = scripted(TO_GOAL);
  assert.deepEqual(a.world.state(), b.world.state());
  assert.deepEqual(a.log.events.map((e) => [e.tick, e.type]), b.log.events.map((e) => [e.tick, e.type]));
});

test("replaying the log gives the logged end state", () => {
  const wander: Record<number, Act> = {
    0: { keys: ["w", "d"], yaw: 33.3, pitch: -7 },
    42: { keys: [], yaw: -12.5, pitch: 3 },
    200: { keys: ["a"] },
    254: { keys: [] },
    400: { keys: ["s", "a"] },
    550: { keys: [] },
  };
  for (const plan of [TO_GOAL, wander]) {
    const ep = scripted(plan);
    const json = JSON.parse(JSON.stringify(ep.log.events));
    const { episode, original } = replay(testRoom, json);
    assert.deepEqual(episode.end, ep.end);
    assert.deepEqual(episode.world.state(), original?.state);
  }
});

test("the live clock runs 60 ticks per second of wall time, at any world speed", async () => {
  let fake = 0;
  for (const speed of [1, 2]) {
    fake = 0;
    const ep = new Episode({ task: testRoom, seed: 1, mode: "agent", speed }, new HeldInput(), new EventLog(() => fake));
    const clock = new LiveClock(ep, speed, () => fake);
    clock.start();
    clock.stop();
    fake = 1000;
    clock.catchUp();
    assert.equal(ep.tick, 60 * speed);
    fake = 5000;
    clock.catchUp();
    assert.equal(ep.tick, 300 * speed);
    assert.ok(ep.log.events.some((e) => e.type === "lag"), "falling behind by > 1 s is logged");
  }
});
