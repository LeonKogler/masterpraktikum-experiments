// RAPID-3D web app. Three views, chosen by the URL hash:
//   #/                       task list for human players (with settings and past results)
//   #/play/<task>?seed=<n>   play one episode as a human
//   #/agent                  agent mode: connect to the Python gateway and let it drive

import "./style.css";
import { LiveClock } from "../platform/clock.ts";
import { FRAME_HEIGHT, FRAME_WIDTH, TICK_HZ } from "../platform/constants.ts";
import { Episode } from "../platform/episode.ts";
import { FrameRenderer } from "../platform/renderer.ts";
import { AgentSession } from "../platform/session.ts";
import { type TaskSpec } from "../platform/task.ts";
import { TASKS } from "../tasks/index.ts";
import { HumanInput } from "./human_input.ts";
import { downloadJson, loadSettings, nextSeed, resultsFor, saveSettings, storeResult } from "./results.ts";

const app = document.getElementById("app") as HTMLElement;
let cleanup: (() => void) | null = null;

type Child = Node | string | null | undefined | false;
function h(tag: string, attrs: Record<string, string | ((e: Event) => void)> = {}, ...children: Child[]): HTMLElement {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (typeof v === "function") el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const c of children) if (c) el.append(c);
  return el;
}

const CATEGORY_LABEL: Record<string, string> = {
  reflex: "Reflex",
  planning: "Planning",
  combined: "Reflex + planning",
  test: "Platform test",
};

function controlsList(task: TaskSpec): HTMLElement {
  return h(
    "ul",
    { class: "keys" },
    ...Object.entries(task.keys).map(([k, v]) => h("li", {}, h("kbd", {}, k), ` ${v}`)),
    h("li", {}, h("kbd", {}, "mouse"), " or ", h("kbd", {}, "← → ↑ ↓"), " turn the view"),
  );
}

// ---- task list ---------------------------------------------------------------------------
function listView(): void {
  const s = loadSettings();
  const participant = h("input", { value: s.participant, placeholder: "e.g. P01" }) as HTMLInputElement;
  const showClock = h("input", { type: "checkbox" }) as HTMLInputElement;
  showClock.checked = s.showClock;
  const mouse = h("input", { type: "number", step: "0.01", min: "0.01", value: String(s.mouseDegPerPx) }) as HTMLInputElement;
  const save = () => {
    saveSettings({ ...loadSettings(), participant: participant.value.trim(), showClock: showClock.checked, mouseDegPerPx: Number(mouse.value) || 0.15 });
    render();
  };
  for (const el of [participant, showClock, mouse]) el.addEventListener("change", save);

  const groups = new Map<string, TaskSpec[]>();
  for (const t of TASKS.values()) {
    const g = t.hidden ? "test" : t.category;
    groups.set(g, [...(groups.get(g) ?? []), t]);
  }

  const card = (t: TaskSpec) => {
    const who = loadSettings().participant;
    const mine = who ? resultsFor(who, t.id) : [];
    const wins = mine.filter((r) => r.end.success);
    const best = wins.length ? Math.min(...wins.map((r) => r.end.time_ms)) : null;
    const seed = h("input", { type: "number", min: "1", step: "1", value: String(who ? nextSeed(who, t.id) : 1), class: "seed" }) as HTMLInputElement;
    const play = h("button", {
      onclick: () => {
        if (!loadSettings().participant) {
          participant.focus();
          participant.classList.add("missing");
          return;
        }
        location.hash = `#/play/${t.id}?seed=${seed.value}`;
      },
    }, "Play");
    return h(
      "article",
      { class: "task" },
      h("header", {}, h("h3", {}, t.title), h("span", { class: `badge ${t.category}` }, CATEGORY_LABEL[t.category] ?? t.category)),
      h("p", {}, t.description),
      h("p", { class: "sentence" }, "Task: ", h("q", {}, t.sentence)),
      controlsList(t),
      h("p", { class: "meta" }, `Time limit ${t.timeLimitS} s · id ${t.id}`),
      who ? h("p", { class: "meta" }, `${who}: ${mine.length} played, ${wins.length} solved` + (best !== null ? `, best ${(best / 1000).toFixed(2)} s` : "")) : null,
      h("div", { class: "row" }, h("label", {}, "Seed ", seed), play),
    );
  };

  const order = ["reflex", "planning", "combined", "test"];
  const sections = order
    .filter((g) => groups.has(g))
    .map((g) => h("section", {}, h("h2", {}, g === "test" ? "Platform tests (not part of the benchmark)" : CATEGORY_LABEL[g]), h("div", { class: "grid" }, ...(groups.get(g) ?? []).map(card))));

  app.replaceChildren(
    h("h1", {}, "RAPID-3D"),
    h("p", { class: "lead" }, "Reflex And Planning In Dynamic worlds. The world never pauses. You see what an agent sees and get the same task sentence and keys."),
    h(
      "section",
      { class: "settings" },
      h("label", {}, "Participant ", participant),
      h("label", {}, showClock, " Show time left while playing (agents do not see it)"),
      h("label", {}, "Mouse: degrees per pixel ", mouse),
      h("a", { href: "#/agent" }, "Agent mode →"),
    ),
    ...(sections.length ? sections : [h("p", {}, "No tasks found in src/tasks/.")]),
  );
}

// ---- human play ----------------------------------------------------------------------------
function playView(taskId: string, seed: number): void {
  const task = TASKS.get(taskId);
  if (!task) {
    app.replaceChildren(h("p", {}, `Unknown task ${taskId}. `, h("a", { href: "#/" }, "Back")));
    return;
  }
  const settings = loadSettings();
  const renderer = new FrameRenderer();
  const view = h("div", { class: "view" }, renderer.canvas);
  const overlay = h("div", { class: "overlay" });
  view.append(overlay);
  const clockEl = h("span", { class: "clock" });
  const hint = h("span", { class: "hint" }, "Click the view to capture the mouse; Esc releases it. The world does not pause.");
  app.replaceChildren(
    h("p", {}, h("a", { href: "#/" }, "← Tasks")),
    view,
    h("div", { class: "hud" }, h("span", { class: "sentence" }, "Task: ", h("q", {}, task.sentence)), settings.showClock ? clockEl : null),
    h("p", {}, hint),
  );

  const input = new HumanInput(renderer.canvas, Object.keys(task.keys), settings);
  const episode = new Episode(
    { task, seed, mode: "human", meta: { participant: settings.participant, show_clock: settings.showClock, mouse_deg_per_px: settings.mouseDegPerPx, arrow_deg_per_s: settings.arrowDegPerS } },
    input,
  );
  const clock = new LiveClock(episode);
  let raf = 0;
  const draw = () => {
    raf = requestAnimationFrame(draw);
    renderer.render(episode.world);
    if (settings.showClock) {
      const left = Math.max(0, task.timeLimitS - episode.tick / TICK_HZ);
      clockEl.textContent = `${left.toFixed(1)} s left`;
    }
  };
  draw();
  renderer.canvas.addEventListener("click", () => renderer.canvas.requestPointerLock());

  // briefing, then a 3 s countdown with the first frame visible, then the clock starts
  overlay.replaceChildren(
    h("div", { class: "card" },
      h("h2", {}, task.title),
      h("p", {}, "Task: ", h("q", {}, task.sentence)),
      controlsList(task),
      h("p", { class: "meta" }, `Seed ${seed} · participant ${settings.participant}`),
      h("button", {
        onclick: () => {
          renderer.canvas.requestPointerLock();
          let n = 3;
          overlay.replaceChildren(h("div", { class: "count" }, String(n)));
          const t = setInterval(() => {
            n -= 1;
            if (n > 0) {
              overlay.replaceChildren(h("div", { class: "count" }, String(n)));
              return;
            }
            clearInterval(t);
            overlay.replaceChildren();
            input.flush();
            clock.start();
          }, 1000);
        },
      }, "Start"),
    ),
  );

  episode.onEnd = async (end) => {
    clock.stop();
    document.exitPointerLock();
    const summary = await storeResult(settings.participant, task.id, seed, end, episode.log.events);
    const again = nextSeed(settings.participant, task.id);
    overlay.replaceChildren(
      h("div", { class: "card" },
        h("h2", {}, end.success ? "Solved" : end.reason === "time_limit" ? "Time is up" : "Ended"),
        h("p", {}, `${(end.time_ms / 1000).toFixed(2)} s · ${end.deaths} deaths · seed ${seed}`),
        h("p", { class: "meta" }, summary.stored_as ? `Saved to ${summary.stored_as}` : "No gateway running: the log was not saved on disk. Download it below."),
        h("div", { class: "row" },
          h("button", { onclick: () => { location.hash = `#/play/${task.id}?seed=${again}&t=${Date.now()}`; } }, `Next seed (${again})`),
          h("button", { onclick: () => downloadJson(`${task.id}_seed${seed}_${settings.participant}.json`, { summary, log: episode.log.events }) }, "Download log"),
          h("button", { onclick: () => { location.hash = "#/"; } }, "Back to tasks"),
        ),
      ),
    );
  };

  cleanup = () => {
    if (!episode.end && episode.tick > 0) episode.abort();
    clock.stop();
    cancelAnimationFrame(raf);
    input.dispose();
    renderer.dispose();
    if (document.pointerLockElement) document.exitPointerLock();
  };
}

// ---- agent mode ----------------------------------------------------------------------------
function agentView(): void {
  const params = new URLSearchParams(location.hash.split("?")[1] ?? "");
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const url = params.get("gateway") ?? `${proto}://${location.host}/ws`;
  const renderer = new FrameRenderer();
  const status = h("pre", { class: "status" }, `connecting to ${url} …`);
  const lastActs = h("pre", { class: "status" });
  app.replaceChildren(
    h("p", {}, h("a", { href: "#/" }, "← Tasks")),
    h("h2", {}, "Agent mode"),
    h("div", { class: "view" }, renderer.canvas),
    status,
    lastActs,
    h("p", { class: "meta" }, `Frames are ${FRAME_WIDTH}×${FRAME_HEIGHT}. Keep this tab visible: browsers slow down hidden tabs, and the platform then logs lag.`),
  );

  let ws: WebSocket | null = null;
  let raf = 0;
  let retry: ReturnType<typeof setTimeout> | null = null;
  let session: AgentSession | null = null;
  let closed = false;

  const draw = () => {
    raf = requestAnimationFrame(draw);
    const ep = session?.episode;
    if (!ep) return;
    renderer.render(ep.world);
    status.textContent = `connected to ${url}\nepisode: ${ep.task.id} seed ${ep.seed} · tick ${ep.tick} · ${(ep.timeMs / 1000).toFixed(1)} s · deaths ${ep.deaths}${ep.end ? ` · ended: ${ep.end.reason}` : ""}`;
  };
  draw();

  const connect = () => {
    ws = new WebSocket(url);
    session = new AgentSession(TASKS, {
      capture: (world) => renderer.capturePng(world),
      send: (msg) => ws?.readyState === WebSocket.OPEN && ws.send(JSON.stringify(msg)),
    });
    ws.onopen = () => {
      status.textContent = `connected to ${url}, waiting for reset`;
      session?.hello();
    };
    ws.onmessage = (e) => {
      const msg = JSON.parse(String(e.data));
      if (msg.op === "act") {
        const turn = msg.yaw || msg.pitch ? `, turn ${String(msg.yaw ?? 0)}° / ${String(msg.pitch ?? 0)}°` : "";
        lastActs.textContent = `last act at tick ${session?.episode?.tick ?? "?"}: keys [${(msg.keys ?? []).join(", ")}]${turn}`;
      }
      session?.handle(msg);
    };
    ws.onclose = () => {
      session?.stop();
      if (closed) return;
      status.textContent = `not connected to ${url}; retrying every 2 s. Start the gateway (see README).`;
      retry = setTimeout(connect, 2000);
    };
  };
  connect();

  cleanup = () => {
    closed = true;
    if (retry) clearTimeout(retry);
    session?.stop();
    ws?.close();
    cancelAnimationFrame(raf);
    renderer.dispose();
  };
}

// ---- router --------------------------------------------------------------------------------
function render(): void {
  cleanup?.();
  cleanup = null;
  const [path, query] = location.hash.replace(/^#/, "").split("?");
  const parts = path.split("/").filter(Boolean);
  const q = new URLSearchParams(query ?? "");
  if (parts[0] === "play" && parts[1]) playView(parts[1], Math.max(1, Number.parseInt(q.get("seed") ?? "1", 10) || 1));
  else if (parts[0] === "agent") agentView();
  else listView();
}

window.addEventListener("hashchange", render);
render();
