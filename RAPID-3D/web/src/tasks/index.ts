// The task registry. Every src/tasks/<id>/task.ts that default-exports a TaskSpec is found
// here automatically (Vite's import.meta.glob), so adding a task needs no change in this file.

import { type TaskSpec } from "../platform/task.ts";

const CATEGORY_ORDER = ["reflex", "planning", "combined", "test"];

const modules = import.meta.glob<{ default: TaskSpec }>("./*/task.ts", { eager: true });

export const TASKS: ReadonlyMap<string, TaskSpec> = new Map(
  Object.entries(modules)
    .map(([path, m]) => {
      const spec = m.default;
      const folder = path.split("/")[1];
      if (!spec || spec.id !== folder) throw new Error(`${path}: default export must be a TaskSpec with id "${folder}"`);
      return spec;
    })
    .sort((a, b) => CATEGORY_ORDER.indexOf(a.category) - CATEGORY_ORDER.indexOf(b.category) || a.id.localeCompare(b.id))
    .map((t) => [t.id, t] as const),
);
