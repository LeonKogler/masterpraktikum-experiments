// What a task receives every tick. Agents and human players both end up here: the executor
// turns action lists into TickInputs, the human input turns keyboard and mouse into them.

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
