// The executor (proposal, "Architecture"): plain code that turns an action list into key
// states and turns at exact ticks.
//
// Rules (proposal, "Interfaces"; same as the E0 scene):
// - A list submitted between two ticks takes effect at the next tick.
// - Actions run one after another in list order.
// - A turn is applied at once: all turns at the head of the list are applied in the same
//   tick as the first tick of the key press or wait that follows them.
// - ["keys", ms] holds the keys for round(ms / 1000 * 60) ticks (at least one), ["wait", ms]
//   holds nothing for as long.
// - A newer list replaces the rest of a running one. When a list has run out, nothing is
//   held, so no key stays pressed while a model thinks.

import { type Action } from "./actions.ts";
import { ticksOfMs } from "./constants.ts";
import { type InputSource, type TickInput } from "./input.ts";

type Item = { kind: "turn"; yaw: number; pitch: number } | { kind: "hold"; keys: Set<string>; ticks: number };

const EMPTY = new Set<string>();

export class Executor implements InputSource {
  private queue: Item[] = [];
  /** Called after the tick in which the last action of a list ran. */
  onListDone: ((tick: number) => void) | null = null;

  /** Replace whatever is still running by this list. Returns the number of ticks it will take
   *  (a list of turns only takes the one tick in which the turns are applied). */
  submit(actions: readonly Action[]): number {
    this.queue = actions.map((a): Item =>
      a.kind === "turn"
        ? { kind: "turn", yaw: a.yaw, pitch: a.pitch }
        : { kind: "hold", keys: a.kind === "hold" ? new Set(a.keys) : new Set(), ticks: ticksOfMs(a.ms) },
    );
    return durationTicks(actions);
  }

  /** Drop the running list: nothing is held from the next tick on. */
  clear(): void {
    this.queue = [];
  }

  get busy(): boolean {
    return this.queue.length > 0;
  }

  next(tick: number): TickInput {
    if (this.queue.length === 0) return { keys: EMPTY, yaw: 0, pitch: 0 };
    let yaw = 0;
    let pitch = 0;
    while (this.queue.length && this.queue[0].kind === "turn") {
      const t = this.queue.shift() as Extract<Item, { kind: "turn" }>;
      yaw += t.yaw;
      pitch += t.pitch;
    }
    let keys: ReadonlySet<string> = EMPTY;
    const head = this.queue[0];
    if (head && head.kind === "hold") {
      keys = head.keys;
      head.ticks -= 1;
      if (head.ticks <= 0) this.queue.shift();
    }
    if (this.queue.length === 0) this.onListDone?.(tick);
    return { keys, yaw, pitch };
  }
}

/** Ticks a list takes from the tick it starts in. */
export function durationTicks(actions: readonly Action[]): number {
  let n = 0;
  for (const a of actions) if (a.kind !== "turn") n += ticksOfMs(a.ms);
  return Math.max(n, actions.length ? 1 : 0);
}
