// Episodes: time limit, success, determinism (R5) and replay from the log (R7).
import assert from "node:assert/strict";
import { test } from "node:test";
import { checkActions } from "../src/platform/actions.ts";
import { LiveClock } from "../src/platform/clock.ts";
import { Episode } from "../src/platform/episode.ts";
import { Executor } from "../src/platform/executor.ts";
import { EventLog } from "../src/platform/log.ts";
import { replay } from "../src/platform/replay.ts";
import testRoom from "../src/tasks/test_room/task.ts";

const acts = (raw: unknown) => {
  const r = checkActions(raw, Object.keys(testRoom.keys));
  if (!r.ok) throw new Error(r.error);
  return r.actions;
};

/** A scripted agent that submits lists at fixed ticks. */
function scripted(plan: Record<number, unknown>) {
  const ex = new Executor();
  const ep = new Episode({ task: testRoom, seed: 3, mode: "agent" }, ex, new EventLog(() => 0));
  while (!ep.end) {
    const raw = plan[ep.tick];
    if (raw) ex.submit(acts(raw));
    ep.step();
  }
  return ep;
}

// from (-2.5, 2.5) the goal centre (2, -2) is at yaw 45 degrees, 6.36 m away
const TO_GOAL = { 0: [["turn", 75, 0], ["w", 2000]], 130: [["w", 2000]] };

test("walking to the green field ends the episode with success", () => {
  const ep = scripted(TO_GOAL);
  assert.equal(ep.end?.reason, "success");
  assert.ok(ep.end!.tick < 300, `tick ${ep.end!.tick}`);
  assert.equal((ep.world.state() as { in_goal: boolean }).in_goal, true);
});

test("an episode without success ends at the time limit (30 s = 1800 ticks)", () => {
  const ep = scripted({ 0: [["turn", -90, 0], ["w", 1000]] });
  assert.equal(ep.end?.reason, "time_limit");
  assert.equal(ep.end?.tick, 1800);
});

test("the same seed and inputs give the same episode", () => {
  const a = scripted(TO_GOAL), b = scripted(TO_GOAL);
  assert.deepEqual(a.world.state(), b.world.state());
  assert.deepEqual(a.log.events.map((e) => [e.tick, e.type]), b.log.events.map((e) => [e.tick, e.type]));
});

test("replaying the log gives the logged end state", () => {
  for (const plan of [TO_GOAL, { 0: [["turn", 33.3, -7], ["w+d", 700], ["turn", -12.5, 3]], 200: [["a", 900]], 400: [["s+a", 2500]] }]) {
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
    const ep = new Episode({ task: testRoom, seed: 1, mode: "agent", speed }, new Executor(), new EventLog(() => fake));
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
