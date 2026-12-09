// Replay a logged episode (agent run folder log.json, or a human result file) and check that
// the re-simulated end state equals the logged one (R5, R7).
//   node scripts/replay.ts ../runs/agent/<run>/log.json
import { readFileSync } from "node:fs";
import { type LogEvent } from "../src/platform/log.ts";
import { replay } from "../src/platform/replay.ts";
import { loadTasks } from "./node_tasks.ts";

const file = process.argv[2];
if (!file) {
  console.error("usage: node scripts/replay.ts <log.json | human result.json>");
  process.exit(2);
}
const data = JSON.parse(readFileSync(file, "utf8"));
const events: LogEvent[] = Array.isArray(data) ? data : data.log;
const start = events.find((e) => e.type === "episode_start");
const task = (await loadTasks()).get(String(start?.task));
if (!task) throw new Error(`unknown task ${String(start?.task)}`);
const { episode, original } = replay(task, events);
const same = JSON.stringify(episode.world.state()) === JSON.stringify(original?.state) && episode.end?.reason === original?.reason;
console.log(JSON.stringify({ task: task.id, seed: start?.seed, logged_end: original && { reason: original.reason, tick: original.tick }, replayed_end: episode.end, same }, null, 1));
process.exit(same ? 0 : 1);
