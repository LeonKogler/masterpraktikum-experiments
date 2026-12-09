// The test room must reproduce the E0 recording exactly: replay the recorded sequential run
// (think, then run the action list, then look) and compare the position and view at every one
// of the 60 recorded frames.
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { ticksOfMs } from "../src/platform/constants.ts";
import { NO_INPUT, type TickInput } from "../src/platform/input.ts";
import testRoom from "../src/tasks/test_room/task.ts";
import { expandList } from "./e0_lists.ts";

const FRAMES = new URL("../../../E0/experiments/frames/test_room/frames.json", import.meta.url);

test("test room reproduces the 60 E0 frames", { skip: !existsSync(FRAMES) && "E0 frames not found" }, () => {
  const rec = JSON.parse(readFileSync(FRAMES, "utf8"));
  const world = testRoom.create(0);
  let tick = 0;
  const step = (input: TickInput) => world.step(input, ++tick);
  for (let k = 0; k < rec.frames.length; k++) {
    const f = rec.frames[k];
    const s = world.state() as { x: number; z: number; yaw: number; pitch: number };
    assert.equal(tick, f.tick, `frame ${k}: tick`);
    assert.equal(Math.round(s.x * 1000) / 1000, f.x_m, `frame ${k}: x`);
    assert.equal(Math.round(s.z * 1000) / 1000, f.z_m, `frame ${k}: z`);
    assert.equal(s.yaw, f.yaw_deg, `frame ${k}: yaw`);
    assert.equal(s.pitch, f.pitch_deg, `frame ${k}: pitch`);
    const turn = rec.turns[k];
    if (!turn) break;
    for (let i = 0; i < ticksOfMs(turn.think_ms); i++) step(NO_INPUT);
    for (const input of expandList(turn.actions)) step(input);
  }
});
