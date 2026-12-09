// HeldInput: what the agent's act does to the ticks that follow.
import assert from "node:assert/strict";
import { test } from "node:test";
import { HeldInput } from "../src/platform/input.ts";

const keys = (h: HeldInput, tick: number) => [...h.next(tick).keys].sort().join("+");

test("keys stay held until the next act", () => {
  const h = new HeldInput();
  assert.equal(keys(h, 1), "");
  h.set(["w", "d"]);
  assert.deepEqual([keys(h, 2), keys(h, 3), keys(h, 4)], ["d+w", "d+w", "d+w"]);
  h.set([]);
  assert.equal(keys(h, 5), "");
});

test("a turn is applied once, in the next tick", () => {
  const h = new HeldInput();
  h.set(["w"], -30, 5);
  const a = h.next(1), b = h.next(2);
  assert.deepEqual([a.yaw, a.pitch, b.yaw, b.pitch], [-30, 5, 0, 0]);
  assert.equal(b.keys.has("w"), true);
});

test("several acts within one tick: turns add up, the last keys win", () => {
  const h = new HeldInput();
  h.set(["w"], 10, 0);
  h.set(["a"], 20, -3);
  const t = h.next(1);
  assert.deepEqual([[...t.keys], t.yaw, t.pitch], [["a"], 30, -3]);
});
