import assert from "node:assert/strict";
import { test } from "node:test";
import { checkActions } from "../src/platform/actions.ts";
import { Executor } from "../src/platform/executor.ts";

const list = (raw: unknown) => {
  const r = checkActions(raw, ["w", "a", "s", "d"]);
  if (!r.ok) throw new Error(r.error);
  return r.actions;
};
const run = (ex: Executor, n: number) => Array.from({ length: n }, (_, i) => ex.next(i + 1));

test("turns are applied in the same tick as the first tick of the next key press", () => {
  const ex = new Executor();
  assert.equal(ex.submit(list([["turn", -30, 5], ["turn", 10, 0], ["w", 50]])), 3);
  const t = run(ex, 4);
  assert.deepEqual([t[0].yaw, t[0].pitch, [...t[0].keys]], [-20, 5, ["w"]]);
  assert.deepEqual(t.map((i) => [...i.keys].join("+")), ["w", "w", "w", ""]);
  assert.equal(t[1].yaw, 0);
});

test("durations round to ticks at 60 Hz, at least one tick", () => {
  const ex = new Executor();
  assert.equal(ex.submit(list([["w", 400], ["wait", 100], ["d", 5]])), 24 + 6 + 1);
  const t = run(ex, 32);
  assert.equal(t.filter((i) => i.keys.has("w")).length, 24);
  assert.equal(t.filter((i) => i.keys.has("d")).length, 1);
  assert.equal(t[30].keys.has("d"), true);
  assert.equal(t[31].keys.size, 0);
});

test("keys pressed together are held together", () => {
  const ex = new Executor();
  ex.submit(list([["w+d", 50]]));
  assert.deepEqual([...ex.next(1).keys].sort(), ["d", "w"]);
});

test("a newer list replaces the rest of the running one", () => {
  const ex = new Executor();
  ex.submit(list([["w", 1000]]));
  run(ex, 10);
  ex.submit(list([["a", 50]]));
  const t = run(ex, 4);
  assert.deepEqual(t.map((i) => [...i.keys].join()), ["a", "a", "a", ""]);
});

test("nothing is held after a list has run out, and the done callback fires once", () => {
  const ex = new Executor();
  const done: number[] = [];
  ex.onListDone = (tick) => done.push(tick);
  ex.submit(list([["turn", 90, 0]]));
  const t = run(ex, 3);
  assert.equal(t[0].yaw, 90);
  assert.equal(t[1].yaw, 0);
  assert.deepEqual(done, [1]);
  assert.equal(ex.busy, false);
});

test("clear drops the running list", () => {
  const ex = new Executor();
  ex.submit(list([["w", 1000]]));
  ex.clear();
  assert.equal(ex.next(1).keys.size, 0);
});
