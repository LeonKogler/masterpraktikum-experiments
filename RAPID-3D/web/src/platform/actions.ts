// The action format (proposal, "Interfaces"; same rules as the E0 checker).
//
//   [["turn", -30, 0], ["w", 400], ["w+d", 200], ["wait", 300]]
//
// - ["<keys>", ms]     hold the keys for ms milliseconds, then release them; keys pressed
//                      together are joined with "+".
// - ["turn", yaw, pitch]  turn the view at once by yaw and pitch in degrees; negative yaw
//                      turns left, positive pitch looks up; pitch stops at +-90.
// - ["wait", ms]       press nothing for ms milliseconds.
// A list holds 1 to MAX_ACTIONS actions, which run one after another.
//
// The same rules are implemented in python/rapid3d/actions.py; spec/action_cases.json holds
// the cases both must agree on.

import { MAX_ACTIONS } from "./constants.ts";

export type Action =
  | { kind: "hold"; keys: string[]; ms: number }
  | { kind: "wait"; ms: number }
  | { kind: "turn"; yaw: number; pitch: number };

export type RawAction = [string, number] | ["turn", number, number];

export type CheckResult = { ok: true; actions: Action[] } | { ok: false; error: string };

const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const show = (v: unknown): string => JSON.stringify(v);

/** Check a raw action list (already parsed from JSON) against the format and the task's keys. */
export function checkActions(raw: unknown, keys: Iterable<string>): CheckResult {
  const allowed = new Set(keys);
  if (!Array.isArray(raw)) {
    return { ok: false, error: 'no action list: "actions" is missing or not a list' };
  }
  if (raw.length > 0 && typeof raw[0] === "string") {
    return {
      ok: false,
      error: `single action without the outer list: got ${show(raw)}, expected [${show(raw)}]`,
    };
  }
  if (raw.length < 1 || raw.length > MAX_ACTIONS) {
    return { ok: false, error: `${raw.length} actions; 1 to ${MAX_ACTIONS} are allowed` };
  }
  const out: Action[] = [];
  for (const a of raw) {
    if (!Array.isArray(a) || a.length < 2) {
      return { ok: false, error: `action is not a list like ["w", 400]: ${show(a)}` };
    }
    if (a[0] === "turn") {
      if (a.length !== 3 || !isNum(a[1]) || !isNum(a[2])) {
        return { ok: false, error: `turn needs yaw and pitch in degrees, like ["turn", -30, 0]: ${show(a)}` };
      }
      out.push({ kind: "turn", yaw: a[1], pitch: a[2] });
      continue;
    }
    if (a.length !== 2 || !isNum(a[1]) || a[1] <= 0) {
      return { ok: false, error: `key press or wait needs one positive duration in ms: ${show(a)}` };
    }
    if (a[0] === "wait") {
      out.push({ kind: "wait", ms: a[1] });
      continue;
    }
    const parts = typeof a[0] === "string" ? a[0].split("+") : null;
    if (!parts || !parts.every((k) => allowed.has(k))) {
      const list = [...allowed].sort().join(", ");
      return { ok: false, error: `unknown key (allowed: ${list}): ${show(a)}` };
    }
    out.push({ kind: "hold", keys: [...new Set(parts)], ms: a[1] });
  }
  return { ok: true, actions: out };
}
