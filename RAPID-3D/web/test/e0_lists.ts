// E0-style action lists, expanded to one TickInput per tick. The platform has no action lists
// any more; agents that use them run them on their side (python/rapid3d/vlm/actions.py,
// run_actions) with the same rules, timed by the wall clock instead of exact ticks:
// - turns at the head of the list are applied in the first tick of the next key press;
// - ["keys", ms] and ["wait", ms] last round(ms / 1000 * 60) ticks, at least one;
// - after the list nothing is held.
import { ticksOfMs } from "../src/platform/constants.ts";
import { type TickInput } from "../src/platform/input.ts";

export type RawAction = [string, number] | [string, number, number];

export function expandList(actions: readonly RawAction[]): TickInput[] {
  const out: TickInput[] = [];
  let yaw = 0;
  let pitch = 0;
  for (const a of actions) {
    if (a[0] === "turn") {
      yaw += a[1];
      pitch += a[2] ?? 0;
      continue;
    }
    const keys = new Set(a[0] === "wait" ? [] : a[0].split("+"));
    for (let i = 0; i < ticksOfMs(a[1]); i++) {
      out.push({ keys, yaw, pitch });
      yaw = 0;
      pitch = 0;
    }
  }
  if (yaw !== 0 || pitch !== 0 || out.length === 0) out.push({ keys: new Set(), yaw, pitch });
  return out;
}
