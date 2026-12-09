// The platform's action check must agree with spec/action_cases.json (the Python harness
// runs the same cases in python/tests/test_actions.py).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { checkActions } from "../src/platform/actions.ts";

const spec = JSON.parse(readFileSync(new URL("../../spec/action_cases.json", import.meta.url), "utf8"));

for (const c of spec.cases) {
  test(`check ${JSON.stringify(c.actions)}`, () => {
    const r = checkActions(c.actions, spec.keys);
    assert.equal(r.ok, c.valid, r.ok ? "accepted" : r.error);
    if (!r.ok && c.error) assert.equal(r.error, c.error);
    if (!r.ok && c.error_starts) assert.ok(r.error.startsWith(c.error_starts), r.error);
  });
}
