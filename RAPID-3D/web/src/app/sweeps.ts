// Sweeps in the web app: the form in agent mode (every combination of some options of one
// agent, on several tasks), the sweep view (#/sweeps/<id>) and the comparison of batches
// picked in the results view (#/compare/<id>,<id>,...).

import { type TaskSpec } from "../platform/task.ts";
import { type AgentEntry, type Batch, type ParamValue, type Sweep, getBatch, getSweep, listAgents, paramsLabel, startSweep, stopSweep } from "./agent_runs.ts";
import { comparison } from "./compare.ts";
import { type Child, h } from "./dom.ts";

const DEFAULT_TASKS = ["r3_barrels", "r4_gates"];

/** The sweep form of agent mode. */
export function sweepForm(pageId: string, tasks: TaskSpec[]): { el: HTMLElement; dispose: () => void } {
  const agentSel = h("select", {}) as HTMLSelectElement;
  const optionsBox = h("div", { class: "sweep-options" });
  const taskBox = h("div", { class: "sweep-options" });
  const runs = h("input", { type: "number", min: "1", max: "1000", step: "1", value: "10" }) as HTMLInputElement;
  const seed = h("input", { type: "number", min: "0", step: "1", value: "101" }) as HTMLInputElement;
  const startBtn = h("button", {}, "Start sweep") as HTMLButtonElement;
  const stopBtn = h("button", { class: "secondary" }, "Stop sweep") as HTMLButtonElement;
  stopBtn.disabled = true;
  const count = h("p", { class: "meta" });
  const status = h("p", { class: "progress" });
  let agents: AgentEntry[] = [];
  let checks: { name: string; value: ParamValue; box: HTMLInputElement }[] = [];
  const taskChecks = tasks.map((t) => {
    const box = h("input", { type: "checkbox" }) as HTMLInputElement;
    box.checked = DEFAULT_TASKS.includes(t.id);
    return { id: t.id, box, label: h("label", {}, box, ` ${t.id}`) };
  });
  taskBox.replaceChildren(h("span", { class: "meta" }, "Tasks: "), ...taskChecks.map((c) => c.label));

  const grid = () => {
    const g: Record<string, ParamValue[]> = {};
    for (const c of checks) if (c.box.checked) (g[c.name] ??= []).push(c.value);
    return g;
  };
  const chosenTasks = () => taskChecks.filter((c) => c.box.checked).map((c) => c.id);
  const update = () => {
    const a = agents.find((x) => x.name === agentSel.value);
    const g = grid();
    const n = (a?.params ?? []).reduce((k, p) => k * (g[p.name]?.length ?? 0), 1);
    const eps = n * chosenTasks().length * Number(runs.value || 0);
    const limits = chosenTasks().reduce((sum, id) => sum + (tasks.find((t) => t.id === id)?.timeLimitS ?? 0), 0);
    const hours = (n * Number(runs.value || 0) * limits) / 3600;
    count.textContent = `up to ${n} setting${n === 1 ? "" : "s"} × ${chosenTasks().length} task(s) × ${runs.value} runs = up to ${eps} episodes, ` +
      `at most ${hours.toFixed(1)} h (settings that behave the same, e.g. any spacing with one image, run once). ` +
      `Every batch uses seeds ${seed.value}–${Number(seed.value) + Number(runs.value) - 1}.`;
  };
  const showAgent = () => {
    const a = agents.find((x) => x.name === agentSel.value);
    checks = [];
    optionsBox.replaceChildren(...(a?.params ?? []).map((p) => h("div", {}, h("span", { class: "meta" }, `${p.label ?? p.name}: `),
      ...p.choices.map((c) => {
        const box = h("input", { type: "checkbox" }) as HTMLInputElement;
        box.checked = c === p.default;
        box.addEventListener("change", update);
        checks.push({ name: p.name, value: c, box });
        return h("label", {}, box, ` ${String(c)}`);
      }))));
    if (!a?.params?.length) optionsBox.replaceChildren(h("p", { class: "meta" }, "This agent has no options: the sweep runs it once per task."));
    update();
  };
  agentSel.addEventListener("change", showAgent);
  for (const el of [runs, seed]) el.addEventListener("input", update);
  for (const c of taskChecks) c.box.addEventListener("change", update);
  listAgents().then((list) => {
    agents = list.filter((a) => !a.error);
    agentSel.replaceChildren(...agents.map((a) => h("option", { value: a.name }, a.name)));
    const first = agents.find((a) => a.params?.length) ?? agents[0];
    if (first) agentSel.value = first.name;
    showAgent();
  }).catch(() => undefined);

  let sweepId: string | null = null;
  let poll: ReturnType<typeof setInterval> | null = null;
  const watch = (id: string) => {
    sweepId = id;
    startBtn.disabled = true;
    stopBtn.disabled = false;
    const tick = async () => {
      try {
        const s = await getSweep(id);
        const done = s.items.filter((i) => i.status === "done").length;
        const cur = s.current != null ? s.items[s.current] : null;
        const b = cur ? s.batches?.find((x) => x.id === cur.batch) : null;
        status.replaceChildren(
          `sweep: ${done}/${s.items.length} batches done · ${s.status}`,
          cur ? ` · now ${paramsLabel(cur.params)} on ${cur.task}${b ? `, run ${b.episodes.length + 1}/${b.runs}` : ""}` : "",
          s.error ? ` · ${s.error}` : "", "  ", h("a", { href: `#/sweeps/${id}` }, "comparison →"));
        if (s.status !== "running") {
          if (poll) clearInterval(poll);
          poll = null;
          sweepId = null;
          startBtn.disabled = false;
          stopBtn.disabled = true;
        }
      } catch (e) {
        status.textContent = `lost track of the sweep: ${String((e as Error).message)}`;
      }
    };
    void tick();
    poll = setInterval(tick, 3000);
  };
  startBtn.addEventListener("click", async () => {
    status.textContent = "starting …";
    try {
      const { id, items } = await startSweep({ page_id: pageId, agent: agentSel.value, tasks: chosenTasks(), grid: grid(), runs: Number(runs.value), seed: Number(seed.value) });
      status.textContent = `started: ${items} batches`;
      watch(id);
    } catch (e) {
      status.textContent = `could not start: ${String((e as Error).message)}`;
    }
  });
  stopBtn.addEventListener("click", async () => {
    if (sweepId) await stopSweep(sweepId).catch(() => undefined);
  });

  const el = h("details", { class: "sweep" },
    h("summary", {}, "Sweep: every combination of options, on several tasks"),
    h("section", { class: "settings" }, h("label", {}, "Agent ", agentSel), h("label", {}, "Runs per batch ", runs), h("label", {}, "First seed ", seed), startBtn, stopBtn),
    optionsBox, taskBox, count, status);
  return { el, dispose: () => poll && clearInterval(poll) };
}

/** #/sweeps/<id>: the sweep's plan and progress, and the comparison of its batches. */
export function sweepView(app: HTMLElement, id: string): () => void {
  const head = h("div", {});
  const body = h("div", {});
  let timer: ReturnType<typeof setInterval> | null = null;
  const render = (s: Sweep) => {
    const done = s.items.filter((i) => i.status === "done").length;
    const items: Child[] = s.items.map((i, k) => h("li", { class: k === s.current ? "current" : "" },
      `${paramsLabel(i.params)} on ${i.task}: `,
      i.batch ? h("a", { href: `#/results/${i.batch}` }, i.status) : i.status));
    head.replaceChildren(
      h("h2", {}, `Sweep: ${s.agent}`),
      h("p", { class: "meta" }, `${Object.entries(s.grid).map(([k, v]) => `${k} ∈ {${v.join(", ")}}`).join(" · ") || "no options"} · tasks ${s.tasks.join(", ")} · ` +
        `${s.runs} runs per batch, seeds ${s.seed}–${s.seed + s.runs - 1} · started ${s.started}${s.finished ? ` · finished ${s.finished}` : ""} · id ${s.id}`),
      h("div", { class: "row" },
        h("span", { class: `state ${s.status}` }, s.status),
        h("span", {}, `${done} of ${s.items.length} batches done`),
        s.status === "running" ? h("button", { class: "secondary", onclick: () => void stopSweep(id).then(load) }, "Stop") : null),
      ...(s.error ? [h("p", { class: "error" }, s.error)] : []),
    );
    body.replaceChildren(comparison(s.batches ?? []), h("details", {}, h("summary", {}, `Plan (${s.items.length} batches, in this order)`), h("ol", { class: "plan" }, ...items)));
    if (s.status !== "running" && timer) {
      clearInterval(timer);
      timer = null;
    }
  };
  const load = async () => {
    try {
      render(await getSweep(id));
    } catch (e) {
      head.replaceChildren(h("p", {}, `Could not load sweep ${id}: ${String((e as Error).message)}`));
    }
  };
  void load();
  timer = setInterval(load, 5000);
  app.replaceChildren(h("p", {}, h("a", { href: "#/results" }, "← Agent results")), head, body);
  return () => timer && clearInterval(timer);
}

/** #/compare/<id>,<id>,...: the comparison of batches picked in the results view. */
export function compareView(app: HTMLElement, ids: string[]): () => void {
  const body = h("div", {}, h("p", { class: "meta" }, "loading …"));
  Promise.all(ids.map((id) => getBatch(id)))
    .then((bs: Batch[]) => body.replaceChildren(comparison(bs)))
    .catch((e) => body.replaceChildren(h("p", {}, `Could not load the batches: ${String((e as Error).message)}`)));
  app.replaceChildren(h("p", {}, h("a", { href: "#/results" }, "← Agent results")), h("h2", {}, `Comparison of ${ids.length} batches`), body);
  return () => undefined;
}
