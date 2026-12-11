// What a task is. To add a task, create src/tasks/<id>/task.ts that default-exports a
// TaskSpec; the task list picks it up by itself (src/tasks/index.ts).

import type * as THREE from "three";
import { type TickInput } from "./input.ts";

export type Category = "reflex" | "planning" | "combined" | "test";

export interface CameraPose {
  x: number;
  y: number;
  z: number;
  /** Degrees; 0 looks along -z, positive turns right. */
  yaw: number;
  /** Degrees; positive looks up, within +-90. */
  pitch: number;
}

/** "death" restarts the task from the same seed while the clock keeps running. Tasks with
 *  respawn points report hits as events instead (TaskEvent) and never die. */
export type Outcome = "running" | "success" | "death";

/** Something the world reports to the episode, which counts and logs it:
 *  - "hit": the player touched a hazard and was put back to its last respawn point; the
 *    clock keeps running and reached milestones stay reached;
 *  - "milestone": the player reached milestone k (1..TaskSpec.milestones) for the first time. */
export type TaskEvent =
  | { type: "hit"; hazard: string; [k: string]: unknown }
  | { type: "milestone"; k: number; [k: string]: unknown };

export interface TaskSpec {
  /** Folder name and id in logs, e.g. "test_room". */
  id: string;
  title: string;
  category: Category;
  /** The task in one or two sentences: all the agent is told besides its controls. */
  sentence: string;
  /** Shown to human players in the task list. Must not give away rules the agent has to
   *  find out itself. */
  description: string;
  /** The keys this task uses and what they do, as the agent's prompt lists them. */
  keys: Record<string, string>;
  timeLimitS: number;
  /** Number of milestones on the way to the goal; progress = milestones reached / this.
   *  Tasks without milestones have no progress score. */
  milestones?: number;
  /** Keys that act when pressed rather than while held (e.g. "space" = jump): the world sees
   *  them in TickInput.pressed, once per act or key-down. */
  pressKeys?: string[];
  /** Not part of the benchmark (e.g. the E0 test room): listed separately. */
  hidden?: boolean;
  /** Build a fresh world. All randomness must come from the seed (use Rng). */
  create(seed: number): TaskWorld;
}

export interface TaskWorld {
  /** The three.js scene; built once in create(), objects moved in step(). */
  scene: THREE.Scene;
  /** Advance the world by one tick (1/60 s). The input's turn is applied first. */
  step(input: TickInput, tick: number): void;
  /** Where the first-person camera is. */
  camera(): CameraPose;
  outcome(): Outcome;
  /** Ground-truth state for the log and the evaluator. Never shown to the agent. */
  state(): Record<string, unknown>;
  /** Events since the last call (hits, milestones); the episode asks after every tick. */
  events?(): TaskEvent[];
}
