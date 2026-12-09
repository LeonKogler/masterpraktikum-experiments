// What a task receives every tick. Agents and human players both end up here: HeldInput
// holds what the agent last sent, the human input turns keyboard and mouse into TickInputs.

export interface TickInput {
  /** Keys held during this tick, e.g. {"w", "d"}. */
  keys: ReadonlySet<string>;
  /** View turn applied at the start of this tick, in degrees (negative yaw = left, positive pitch = up). */
  yaw: number;
  pitch: number;
}

export const NO_INPUT: TickInput = Object.freeze({ keys: new Set<string>(), yaw: 0, pitch: 0 });

/** Something that is asked once per tick for the input of that tick. */
export interface InputSource {
  next(tick: number): TickInput;
}

/** Plain-JSON form of a TickInput, as it is logged. */
export interface LoggedInput {
  keys: string[];
  yaw: number;
  pitch: number;
}

export const toLogged = (i: TickInput): LoggedInput => ({ keys: [...i.keys].sort(), yaw: i.yaw, pitch: i.pitch });

export const sameKeys = (a: ReadonlySet<string>, b: ReadonlySet<string>): boolean =>
  a.size === b.size && [...a].every((k) => b.has(k));

/** The agent's input: the keys it last sent stay held until it sends others; a turn is
 *  applied once, in the next tick. Several turns sent within one tick add up. */
export class HeldInput implements InputSource {
  private keys: ReadonlySet<string> = new Set();
  private yaw = 0;
  private pitch = 0;

  set(keys: Iterable<string>, yaw = 0, pitch = 0): void {
    this.keys = new Set(keys);
    this.yaw += yaw;
    this.pitch += pitch;
  }

  next(_tick: number): TickInput {
    const out = { keys: this.keys, yaw: this.yaw, pitch: this.pitch };
    this.yaw = 0;
    this.pitch = 0;
    return out;
  }
}
