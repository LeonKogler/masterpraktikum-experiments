// RAPID-3D web app. Views, chosen by the URL hash:
//   #/                       task list for human players (with settings and past results)
//   #/play/<task>?seed=<n>   play one episode as a human
//   #/agent                  agent mode: this tab runs the world for an agent; pick an agent,
//                            a task and N runs and start a batch, or start a sweep
//   #/results                all sweeps and agent batches; #/results/<id> one batch with its
//                            episodes; #/results/<id>/<run> one episode: timeline, replay, prompts
//   #/sweeps/<id>            one sweep: progress and the comparison of its batches
//   #/compare/<id>,<id>,...  comparison of batches picked in the results view

import "./style.css";
import { LiveClock } from "../platform/clock.ts";
import { FRAME_HEIGHT, FRAME_WIDTH, TICK_HZ } from "../platform/constants.ts";
import { Episode } from "../platform/episode.ts";
import { FrameRenderer } from "../platform/renderer.ts";
import { AgentSession } from "../platform/session.ts";
import { type TaskSpec } from "../platform/task.ts";
import { TASKS } from "../tasks/index.ts";
import { type AgentParam, type Batch, type BatchStatus, type ParamValue, agentLabel, batchFile, getBatch, listAgents, listBatches, listSweeps, percent, seconds, startBatch, stopBatch } from "./agent_runs.ts";
import { batchStats } from "./batch_stats.ts";
import { compareView, sweepForm, sweepView } from "./sweeps.ts";
import { type Child, h } from "./dom.ts";
import { episodeView } from "./episode_view.ts";
import { HumanInput } from "./human_input.ts";
import { downloadJson, loadSettings, nextSeed, resultsFor, saveSettings, storeResult } from "./results.ts";

const app = document.getElementById("app") as HTMLElement;
let cleanup: (() => void) | null = null;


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
      h("a", { href: "#/results" }, "Agent results →"),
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
        h("p", {}, `${(end.time_ms / 1000).toFixed(2)} s · ` +
          (end.milestones_total ? `${end.milestones} of ${end.milestones_total} milestones · ${end.hits} hits` : `${end.deaths} deaths`) + ` · seed ${seed}`),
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
  const pageId = globalThis.crypto?.randomUUID?.() ?? `page-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  const renderer = new FrameRenderer();
  const status = h("pre", { class: "status" }, `connecting to ${url} …`);
  const lastActs = h("pre", { class: "status" });

  // run form
  const agentSel = h("select", {}) as HTMLSelectElement;
  const taskSel = h("select", {}, ...[...TASKS.values()].map((t) => h("option", { value: t.id }, `${t.title} (${t.id})`))) as HTMLSelectElement;
  const runs = h("input", { type: "number", min: "1", max: "1000", step: "1", value: "5" }) as HTMLInputElement;
  const seed = h("input", { type: "number", min: "0", step: "1", value: "1" }) as HTMLInputElement;
  const startBtn = h("button", {}, "Start") as HTMLButtonElement;
  const stopBtn = h("button", { class: "secondary" }, "Stop") as HTMLButtonElement;
  stopBtn.disabled = true;
  const agentInfo = h("p", { class: "meta" });
  const progress = h("p", { class: "progress" });
  // the chosen agent's options (its PARAMS), one select each
  const paramBox = h("section", { class: "settings params" });
  let paramSels: { p: AgentParam; sel: HTMLSelectElement }[] = [];
  let descriptions = new Map<string, string>();
  let paramsOf = new Map<string, AgentParam[]>();
  const showAgent = () => {
    agentInfo.textContent = descriptions.get(agentSel.value) ?? "";
    paramSels = (paramsOf.get(agentSel.value) ?? []).map((p) => {
      const sel = h("select", {}, ...p.choices.map((c) => h("option", { value: String(c) }, String(c)))) as HTMLSelectElement;
      sel.value = String(p.default);
      return { p, sel };
    });
    paramBox.replaceChildren(...paramSels.map(({ p, sel }) => h("label", {}, `${p.label ?? p.name} `, sel)));
    paramBox.hidden = paramSels.length === 0;
  };
  const chosenParams = (): Record<string, ParamValue> =>
    Object.fromEntries(paramSels.map(({ p, sel }) => [p.name, p.choices.find((c) => String(c) === sel.value) ?? sel.value]));
  agentSel.addEventListener("change", showAgent);

  listAgents()
    .then((list) => {
      descriptions = new Map(list.map((a) => [a.name, a.error ? `cannot be loaded: ${a.error}` : a.description]));
      paramsOf = new Map(list.map((a) => [a.name, a.params ?? []]));
      agentSel.replaceChildren(...list.map((a) => {
        const o = h("option", { value: a.name }, a.name) as HTMLOptionElement;
        o.disabled = !!a.error;
        return o;
      }));
      const first = list.find((a) => !a.error);
      if (first) agentSel.value = first.name;
      showAgent();
    })
    .catch((e) => (agentInfo.textContent = `Could not load the agent list: ${String(e.message ?? e)}. Is the gateway running (uv run python -m rapid3d.serve)?`));

  let batchId: string | null = null;
  let poll: ReturnType<typeof setInterval> | null = null;
  const watch = (id: string) => {
    batchId = id;
    startBtn.disabled = true;
    stopBtn.disabled = false;
    const tick = async () => {
      try {
        const b = await getBatch(id);
        const cur = b.current ? ` · now run ${b.current.run} (seed ${b.current.seed})` : "";
        progress.replaceChildren(
          `${agentLabel(b)} on ${b.task}: ${b.episodes.length}/${b.runs} done${cur} · ${b.summary.successes} solved · ${b.status}`,
          b.error ? ` · ${b.error}` : "",
          "  ",
          h("a", { href: `#/results/${id}` }, "results →"),
        );
        if (b.status !== "running") {
          if (poll) clearInterval(poll);
          poll = null;
          batchId = null;
          startBtn.disabled = false;
          stopBtn.disabled = true;
        }
      } catch (e) {
        progress.textContent = `lost track of the batch: ${String((e as Error).message)}`;
      }
    };
    void tick();
    poll = setInterval(tick, 1000);
  };
  startBtn.addEventListener("click", async () => {
    progress.textContent = "starting …";
    try {
      const { id } = await startBatch({ page_id: pageId, agent: agentSel.value, task: taskSel.value, runs: Number(runs.value), seed: Number(seed.value), params: chosenParams() });
      watch(id);
    } catch (e) {
      progress.textContent = `could not start: ${String((e as Error).message)}`;
    }
  });
  stopBtn.addEventListener("click", async () => {
    if (batchId) await stopBatch(batchId).catch(() => undefined);
  });

  const sweep = sweepForm(pageId, [...TASKS.values()].filter((t) => !t.hidden));
  app.replaceChildren(
    h("p", {}, h("a", { href: "#/" }, "← Tasks"), "  ", h("a", { href: "#/results" }, "Agent results →")),
    h("h2", {}, "Agent mode"),
    h(
      "section",
      { class: "settings" },
      h("label", {}, "Agent ", agentSel),
      h("label", {}, "Task ", taskSel),
      h("label", {}, "Runs ", runs),
      h("label", {}, "First seed ", seed),
      startBtn,
      stopBtn,
    ),
    paramBox,
    agentInfo,
    progress,
    sweep.el,
    h("div", { class: "view" }, renderer.canvas),
    status,
    lastActs,
    h("p", { class: "meta" }, `Run k uses seed first seed + k − 1. Frames are ${FRAME_WIDTH}×${FRAME_HEIGHT}. This tab runs the world: keep it open and visible while a batch runs (hidden tabs are slowed down and the platform logs lag; closing the tab ends the batch).`),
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
    status.textContent = `connected to ${url}\nepisode: ${ep.task.id} seed ${ep.seed} · tick ${ep.tick} · ${(ep.timeMs / 1000).toFixed(1)} s · ${ep.task.milestones ? `milestones ${ep.milestones}/${ep.task.milestones} · hits ${ep.hits}` : `deaths ${ep.deaths}`}${ep.end ? ` · ended: ${ep.end.reason}` : ""}`;
  };
  draw();

  const connect = () => {
    ws = new WebSocket(url);
    session = new AgentSession(TASKS, {
      pageId,
      capture: (world) => renderer.capturePng(world),
      send: (msg) => ws?.readyState === WebSocket.OPEN && ws.send(JSON.stringify(msg)),
    });
    ws.onopen = () => {
      status.textContent = `connected to ${url}, waiting for an episode`;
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
    if (poll) clearInterval(poll);
    sweep.dispose();
    session?.stop();
    ws?.close();
    cancelAnimationFrame(raf);
    renderer.dispose();
  };
}

// ---- agent results -------------------------------------------------------------------------
const STATUS_LABEL: Record<BatchStatus, string> = {
  running: "running",
  done: "done",
  stopped: "stopped",
  failed: "failed",
  interrupted: "interrupted (server restarted)",
};

function td(...c: Child[]): HTMLElement {
  return h("td", {}, ...c);
}

function resultsView(): void {
  const body = h("tbody", {});
  const sweepBody = h("tbody", {});
  const sweepBox = h("div", {});
  const note = h("p", { class: "meta" });
  // batches picked for a comparison (kept across reloads of the list)
  const picked = new Set<string>();
  const compareBtn = h("button", { class: "secondary" }, "Compare selected") as HTMLButtonElement;
  const showPicked = () => {
    compareBtn.disabled = picked.size < 2;
    compareBtn.textContent = `Compare selected (${picked.size})`;
  };
  compareBtn.addEventListener("click", () => (location.hash = `#/compare/${[...picked].map(encodeURIComponent).join(",")}`));
  showPicked();
  sweepBox.replaceChildren(h("h3", {}, "Sweeps"), h("table", { class: "results" },
    h("thead", {}, h("tr", {}, ...["Started", "Agent", "Options", "Tasks", "Batches done", "Status"].map((x) => h("th", {}, x)))),
    sweepBody));
  const load = async () => {
    try {
      const [list, sweeps] = await Promise.all([listBatches(), listSweeps().catch(() => [])]);
      note.textContent = list.length ? "" : "No batches yet. Start one in agent mode.";
      sweepBox.hidden = sweeps.length === 0;
      sweepBody.replaceChildren(...sweeps.map((s) => h(
        "tr",
        {},
        td(h("a", { href: `#/sweeps/${s.id}` }, s.started)),
        td(s.agent),
        td(Object.entries(s.grid).map(([k, v]) => `${k} ∈ {${v.join(", ")}}`).join(" · ") || "–"),
        td(s.tasks.join(", ")),
        td(`${s.items.filter((i) => i.status === "done").length}/${s.items.length}`),
        td(h("span", { class: `state ${s.status}` }, STATUS_LABEL[s.status] ?? s.status)),
      )));
      body.replaceChildren(...list.map((b) => {
        const box = h("input", { type: "checkbox" }) as HTMLInputElement;
        box.checked = picked.has(b.id);
        box.addEventListener("change", () => {
          if (box.checked) picked.add(b.id);
          else picked.delete(b.id);
          showPicked();
        });
        return h(
        "tr",
        {},
        td(box),
        td(h("a", { href: `#/results/${b.id}` }, b.started)),
        td(agentLabel(b)),
        td(b.task),
        td(`${b.episodes.length}/${b.runs}`),
        td(h("span", { class: `state ${b.status}` }, STATUS_LABEL[b.status] ?? b.status)),
        td(`${b.summary.successes}/${b.summary.episodes}`, " ", h("span", { class: "meta" }, percent(b.summary.success_rate))),
        td(b.summary.mean_progress == null ? "–" : percent(b.summary.mean_progress)),
        td(seconds(b.summary.mean_time_to_success_ms)),
        td(b.summary.mean_hits == null ? "–" : b.summary.mean_hits.toFixed(1)),
        td(b.sweep ? h("a", { href: `#/sweeps/${b.sweep}` }, "sweep") : ""),
      );
      }));
    } catch (e) {
      note.textContent = `Could not load the batches: ${String((e as Error).message)}. Is the gateway running?`;
    }
  };
  void load();
  const timer = setInterval(load, 3000);
  app.replaceChildren(
    h("p", {}, h("a", { href: "#/" }, "← Tasks"), "  ", h("a", { href: "#/agent" }, "Agent mode →")),
    h("h2", {}, "Agent results"),
    sweepBox,
    note,
    h("h3", {}, "Batches"),
    h("div", { class: "row" }, compareBtn, h("span", { class: "meta" }, "tick two or more batches to compare them")),
    h("table", { class: "results" },
      h("thead", {}, h("tr", {}, ...["", "Started", "Agent", "Task", "Episodes", "Status", "Solved", "Mean progress", "Mean time to success", "Mean hits", ""].map((x) => h("th", {}, x)))),
      body),
    h("p", { class: "meta" }, "Batches are stored in runs/agent/<id>/batch.json. Time to success counts solved episodes only; aborted episodes (stopped batches) are not counted."),
  );
  cleanup = () => clearInterval(timer);
}

function batchView(id: string): void {
  const head = h("div", {});
  const body = h("tbody", {});
  let timer: ReturnType<typeof setInterval> | null = null;
  const render1 = (b: Batch) => {
    const stop = b.status === "running"
      ? h("button", { class: "secondary", onclick: () => void stopBatch(id).then(load) }, "Stop")
      : null;
    const parts: Child[] = [
      h("h2", {}, `${agentLabel(b)} on ${b.task}`),
      h("p", {}, b.description),
      h("p", { class: "meta" },
        `Seeds ${b.seed}–${b.seed + b.runs - 1} · speed ${b.speed} · started ${b.started}` + (b.finished ? ` · finished ${b.finished}` : "") + ` · id ${b.id}`),
      h("div", { class: "row" },
        h("span", { class: `state ${b.status}` }, STATUS_LABEL[b.status] ?? b.status),
        b.current ? h("span", {}, `now run ${b.current.run} (seed ${b.current.seed})`) : null,
        stop),
      b.error ? h("p", { class: "error" }, b.error) : null,
      h("p", {},
        `Solved ${b.summary.successes} of ${b.summary.episodes} (${percent(b.summary.success_rate)}) · ` +
        `time to success: mean ${seconds(b.summary.mean_time_to_success_ms)}, median ${seconds(b.summary.median_time_to_success_ms)} · ` +
        `mean progress ${b.summary.mean_progress == null ? "–" : percent(b.summary.mean_progress)} · ` +
        `mean hits ${b.summary.mean_hits == null ? "–" : b.summary.mean_hits.toFixed(1)}`),
      batchStats(b),
      h("h3", {}, "Episodes"),
    ];
    head.replaceChildren(...parts.filter((x): x is Node | string => !!x));
    body.replaceChildren(...b.episodes.map((e) => h(
      "tr",
      {},
      td(String(e.run)),
      td(String(e.seed)),
      td(h("span", { class: `state ${e.success ? "done" : e.reason === "aborted" ? "failed" : "stopped"}` }, e.reason.replace("_", " "))),
      td(seconds(e.time_ms)),
      td(e.progress == null ? "–" : percent(e.progress)),
      td(String(e.hits ?? "–")),
      td(e.calls == null ? "–" : String(e.calls)),
      td(e.latencies_s?.length ? `${[...e.latencies_s].sort((x, y) => x - y)[Math.floor((e.latencies_s.length - 1) / 2)].toFixed(2)} s` : "–"),
      td(e.cost_usd ? `$${e.cost_usd.toFixed(4)}` : "–"),
      td(String(e.acts)),
      td(e.frames_sampled ? `${e.frames} + ${e.frames_sampled}` : String(e.frames)),
      td(String(e.agent_events)),
      td(e.lag_events ? h("span", { class: "error" }, String(e.lag_events)) : "0"),
      td(h("a", { href: `#/results/${id}/${e.dir}` }, "details"), " · ", h("a", { href: batchFile(id, `${e.dir}/log.json`), download: `${id}_${e.dir}_log.json` }, "log")),
    )));
    if (b.status !== "running" && timer) {
      clearInterval(timer);
      timer = null;
    }
  };
  const load = async () => {
    try {
      render1(await getBatch(id));
    } catch (e) {
      head.replaceChildren(h("p", {}, `Could not load batch ${id}: ${String((e as Error).message)}`));
    }
  };
  void load();
  timer = setInterval(load, 1000);
  app.replaceChildren(
    h("p", {}, h("a", { href: "#/results" }, "← Agent results")),
    head,
    h("table", { class: "results" },
      h("thead", {}, h("tr", {}, ...["Run", "Seed", "Result", "Time", "Progress", "Hits", "Calls", "Latency (median)", "Cost", "Acts", "Frames", "Agent events", "Lag", ""].map((x) => h("th", {}, x)))),
      body),
    h("p", { class: "meta" }, "Acts: calls of page.act. Frames: calls of page.observe (+ frames taken in the background for spaced images, not saved unless sent to the model). Agent events: page.log calls (e.g. model calls). Lag: times the browser fell more than 1 s behind; episodes with lag ran slower than real time for a moment."),
  );
  cleanup = () => {
    if (timer) clearInterval(timer);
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
  else if (parts[0] === "results" && parts[1] && parts[2]) cleanup = episodeView(app, decodeURIComponent(parts[1]), decodeURIComponent(parts[2]));
  else if (parts[0] === "results" && parts[1]) batchView(decodeURIComponent(parts[1]));
  else if (parts[0] === "results") resultsView();
  else if (parts[0] === "sweeps" && parts[1]) cleanup = sweepView(app, decodeURIComponent(parts[1]));
  else if (parts[0] === "compare" && parts[1]) cleanup = compareView(app, parts[1].split(",").map(decodeURIComponent));
  else listView();
}

window.addEventListener("hashchange", render);
render();
