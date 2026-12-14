// The comparison view of several batches (a sweep's, or picked in the results view): one row
// per setting with its score per task and over all tasks, a paired comparison with the best
// setting, and one row per batch with its main statistics.

import { type Batch, agentLabel, paramsLabel } from "./agent_runs.ts";
import { compareSettings } from "./compare_data.ts";
import { type Child, h } from "./dom.ts";

const pct = (x: number | null | undefined) => (x == null ? "–" : `${(x * 100).toFixed(1)} %`);
const num = (x: number | null | undefined, d = 2) => (x == null ? "–" : x.toFixed(d));
const sec = (x: number | null | undefined) => (x == null ? "–" : `${x.toFixed(2)} s`);
const usd = (x: number | null | undefined) => (x == null ? "–" : `$${x.toFixed(4)}`);
const ci = (c: [number, number] | null | undefined, f: (x: number) => string) => (c ? `${f(c[0])} – ${f(c[1])}` : "–");
const signed = (x: number) => `${x >= 0 ? "+" : "−"}${(Math.abs(x) * 100).toFixed(1)}`;

const td = (...c: Child[]) => h("td", {}, ...c);
const table = (head: string[], rows: HTMLElement[]) =>
  h("table", { class: "results stats" }, h("thead", {}, h("tr", {}, ...head.map((x) => h("th", {}, x)))), h("tbody", {}, ...rows));

export function comparison(batches: Batch[]): HTMLElement {
  if (!batches.length) return h("p", { class: "meta" }, "No batch yet.");
  const { tasks, settings } = compareSettings(batches);
  const scoreName = batches.some((b) => b.summary.progress) ? "progress" : "success";

  // ---- by setting
  const rows = settings.map((s, i) => h("tr", { class: i === 0 && s.complete ? "best" : "" },
    td(s.label),
    ...tasks.map((t) => {
      const b = s.byTask.get(t);
      const m = s.taskMeans.get(t);
      return td(b ? h("a", { href: `#/results/${b.id}` }, pct(m)) : "–", b && b.status === "running" ? h("span", { class: "meta" }, " (running)") : null);
    }),
    td(h("strong", {}, pct(s.meanOverTasks))),
    td(i === 0 && s.complete ? "best" : s.vsBest
      ? h("span", {}, `${signed(s.vsBest.mean)} pp `, h("span", { class: "meta" }, `[${ci(s.vsBest.ci, signed)}], n ${s.vsBest.n}`))
      : "–"),
    td(num(s.hits, 1)),
    td(sec(s.latencyMedian)),
    td(num(s.imagesPerCall, 1)),
    td(usd(s.costPerEpisode)),
    td(String(s.episodes)),
  ));
  const parts: Child[] = [
    h("h3", {}, "By setting"),
    table(["Setting", ...tasks.map((t) => `${t}: mean ${scoreName}`), "Mean over tasks", "vs best (paired)", "Hits", "Latency (median)", "Images per call", "Cost per episode", "Episodes"], rows),
    h("p", { class: "meta" },
      `Score: ${scoreName === "progress" ? "progress (milestones reached / total) per episode, or success where a task has no milestones" : "success (0 or 1)"}. `,
      "Mean over tasks weighs every task the same; settings are sorted by it. ",
      "vs best: the difference to the best setting on the same task and seed, in percentage points, with a 95% bootstrap interval of the mean difference; ",
      "an interval that contains 0 means the data cannot tell the two apart. Hits, latency, images and cost: means over the setting's batches."),
  ];

  // ---- by batch
  const brows = [...batches].sort((a, b) => a.task.localeCompare(b.task) || (a.started ?? "").localeCompare(b.started ?? "")).map((b) => {
    const s = b.summary;
    const m = s.model;
    return h("tr", {},
      td(paramsLabel(b.params) === "–" ? agentLabel(b) : (new Set(batches.map((x) => x.agent)).size > 1 ? agentLabel(b) : paramsLabel(b.params))),
      td(b.task),
      td(`${s.episodes}/${b.runs}`, b.status !== "done" ? h("span", { class: "meta" }, ` ${b.status}`) : null),
      td(pct(s.success_rate), " ", h("span", { class: "meta" }, `[${ci(s.success_ci95, pct)}]`)),
      td(s.progress ? pct(s.progress.mean) : "–", " ", h("span", { class: "meta" }, s.progress ? `[${ci(s.progress.ci95, pct)}]` : "")),
      td(num(s.mean_hits, 1)),
      td(s.time_to_success_ms ? sec(s.time_to_success_ms.median / 1000) : "–"),
      td(num(m?.calls_per_episode?.mean, 1)),
      td(num(m?.images_per_call?.mean, 1)),
      td(m ? `${sec(m.latency_s.median)} / ${sec(m.latency_s.p90)}` : "–"),
      td(usd(m?.cost_usd_per_episode?.mean)),
      td(h("a", { href: `#/results/${b.id}` }, "batch")),
    );
  });
  parts.push(
    h("h3", {}, "By batch"),
    table(["Setting", "Task", "Episodes", "Success [95% CI]", "Progress [95% CI]", "Hits", "Time to success (median)", "Calls per episode", "Images per call", "Latency median / p90", "Cost per episode", ""], brows),
    h("button", { class: "secondary", onclick: () => downloadCsv(batches) }, "Download as CSV"),
  );
  return h("section", {}, ...parts);
}

function downloadCsv(batches: Batch[]): void {
  const keys = [...new Set(batches.flatMap((b) => Object.keys(b.params ?? {})))];
  const head = ["batch", "sweep", "agent", ...keys, "task", "status", "episodes", "successes", "success_rate", "success_ci_lo", "success_ci_hi",
    "progress_mean", "progress_sd", "progress_ci_lo", "progress_ci_hi", "hits_mean", "time_to_success_median_s", "calls_per_episode",
    "images_per_call", "latency_median_s", "latency_p90_s", "cost_per_episode_usd", "cost_total_usd"];
  const rows = batches.map((b) => {
    const s = b.summary;
    const m = s.model;
    return [b.id, b.sweep ?? "", b.agent, ...keys.map((k) => b.params?.[k] ?? ""), b.task, b.status, s.episodes, s.successes, s.success_rate ?? "",
      s.success_ci95?.[0] ?? "", s.success_ci95?.[1] ?? "", s.progress?.mean ?? "", s.progress?.sd ?? "", s.progress?.ci95?.[0] ?? "",
      s.progress?.ci95?.[1] ?? "", s.mean_hits ?? "", s.time_to_success_ms ? s.time_to_success_ms.median / 1000 : "",
      m?.calls_per_episode?.mean ?? "", m?.images_per_call?.mean ?? "", m?.latency_s.median ?? "", m?.latency_s.p90 ?? "",
      m?.cost_usd_per_episode?.mean ?? "", m?.cost_usd_total ?? ""];
  });
  const esc = (v: unknown) => {
    const t = String(v);
    return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
  };
  const url = URL.createObjectURL(new Blob([[head, ...rows].map((r) => r.map(esc).join(",")).join("\n") + "\n"], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `comparison_${batches.length}_batches.csv`;
  a.click();
  URL.revokeObjectURL(url);
}
