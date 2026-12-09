// Task registry for Node scripts (the browser uses src/tasks/index.ts with import.meta.glob).
import { existsSync, readdirSync } from "node:fs";
import { type TaskSpec } from "../src/platform/task.ts";

const DIR = new URL("../src/tasks/", import.meta.url);

export async function loadTasks(): Promise<Map<string, TaskSpec>> {
  const out = new Map<string, TaskSpec>();
  for (const id of readdirSync(DIR)) {
    const file = new URL(`${id}/task.ts`, DIR);
    if (!existsSync(file)) continue;
    const spec = (await import(file.href)).default as TaskSpec;
    out.set(spec.id, spec);
  }
  return out;
}
