// Comparison of batches: score per episode, grouping by setting, order, and pairing by seed.
import assert from "node:assert/strict";
import { test } from "node:test";
import { type Batch, type BatchEpisode } from "../src/app/agent_runs.ts";
import { bootstrapCi, compareSettings, score } from "../src/app/compare_data.ts";

const ep = (seed: number, progress: number | null, success = progress === 1): BatchEpisode => ({
  run: seed, seed, dir: "", reason: success ? "success" : "time_limit", tick: 0, time_ms: 0, success,
  deaths: 0, progress, frames: 0, acts: 0, agent_events: 0, lag_events: 0,
});

let n = 0;
const batch = (task: string, params: Record<string, number | string>, progress: (number | null)[]): Batch => ({
  id: `b${n}`, agent: "fast_agent", params, description: "", task, runs: progress.length, seed: 101, speed: 1,
  status: "done", error: null, started: `2026-12-14_00000${n++}`, finished: null, current: null,
  episodes: progress.map((p, i) => ep(101 + i, p)),
  summary: { episodes: progress.length } as Batch["summary"],
});

test("score is progress, or success when a task has no milestones", () => {
  assert.equal(score(ep(1, 0.5)), 0.5);
  assert.equal(score(ep(1, null, true)), 1);
  assert.equal(score(ep(1, null, false)), 0);
  assert.equal(score({ ...ep(1, 0.5), reason: "aborted" }), null);
});

test("bootstrap interval holds the mean and is fixed", () => {
  const xs = [0, 0.25, 0.5, 0.75, 1];
  const ci = bootstrapCi(xs)!;
  assert.ok(ci[0] < 0.5 && 0.5 < ci[1]);
  assert.deepEqual(bootstrapCi(xs), ci);
  assert.deepEqual(bootstrapCi([0.5, 0.5]), [0.5, 0.5]);
  assert.equal(bootstrapCi([]), null);
});

test("settings: best first, tasks weigh the same, paired with the best by seed", () => {
  const a = { frames: 1, spacing_s: "turns" };
  const b = { frames: 4, spacing_s: 1 };
  const c = { frames: 8, spacing_s: 1 };
  const { tasks, settings } = compareSettings([
    batch("r3_barrels", a, [0.25, 0.25]),
    batch("r4_gates", a, [0.5, 0.5]),
    batch("r3_barrels", b, [1, 0.5]),
    batch("r4_gates", b, [0.5, 1]),
    batch("r3_barrels", c, [1, 1]), // misses r4_gates
  ]);
  assert.deepEqual(tasks, ["r3_barrels", "r4_gates"]);
  assert.deepEqual(settings.map((s) => s.params), [b, a, c]);
  assert.equal(settings[0].meanOverTasks, 0.75);
  assert.equal(settings[0].vsBest, null);
  assert.equal(settings[1].meanOverTasks, 0.375);
  // a - b by seed: r3 (-0.75, -0.25), r4 (0, -0.5)
  assert.equal(settings[1].vsBest!.n, 4);
  assert.equal(settings[1].vsBest!.mean, -0.375);
  assert.equal(settings[2].complete, false);
  assert.equal(settings[2].meanOverTasks, null);
  assert.equal(settings[2].vsBest!.n, 2);
});
