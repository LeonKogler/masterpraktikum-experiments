// Fixed interface of the platform (R6): the same for every task and every agent.

export const PLATFORM_VERSION = "0.1.0";

/** The world advances at a fixed rate and never waits for the agent (R3). */
export const TICK_HZ = 60;

/** Frame size sent to the models, as in Realtime-Bench and E0. */
export const FRAME_WIDTH = 768;
export const FRAME_HEIGHT = 432;
export const VERTICAL_FOV_DEG = 60;

/** An action list holds at most this many actions. */
export const MAX_ACTIONS = 4;

/** Game time of a tick in ms, rounded as the E0 prompts show it. */
export const msOfTick = (tick: number): number => Math.round((tick / TICK_HZ) * 1000);

/** Number of ticks a duration in ms lasts; at least one tick. */
export const ticksOfMs = (ms: number): number => Math.max(1, Math.round((ms / 1000) * TICK_HZ));
