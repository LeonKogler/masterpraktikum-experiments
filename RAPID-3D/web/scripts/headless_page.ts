// A stand-in for the agent page that runs in Node: the real AgentSession, clock and tasks,
// but no WebGL, so every frame is the same 1x1 PNG. Used by the end-to-end test of the
// gateway (python/tests/test_gateway.py); not for real runs.
//   node scripts/headless_page.ts ws://127.0.0.1:8780/ws [page id]
import { AgentSession } from "../src/platform/session.ts";
import { loadTasks } from "./node_tasks.ts";

const PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==";
const url = process.argv[2] ?? "ws://127.0.0.1:8780/ws";
const pageId = process.argv[3] ?? `headless-${process.pid}`;
const tasks = await loadTasks();
const ws = new WebSocket(url);
const session = new AgentSession(tasks, {
  pageId,
  capture: () => PIXEL,
  send: (msg) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify(msg)),
});
ws.onopen = () => session.hello();
ws.onmessage = (e) => session.handle(JSON.parse(String(e.data)));
ws.onclose = () => {
  session.stop();
  process.exit(0);
};
