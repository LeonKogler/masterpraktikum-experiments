// The statistics of a batch (python/rapid3d/stats.py computes them; this only shows them):
// outcome, milestones and the agent's model calls, plus a CSV of the episodes.

import { type Batch, type Desc } from "./agent_runs.ts";
import { type Child, h } from "./dom.ts";

type Kind = "ms" | "share" | "count" | "usd" | "s";

const fmt = (x: number | null | undefined, kind: Kind): string => {
  if (x == null || !Number.isFinite(x)) return "–";
  switch (kind) {
    case "ms":
      return `${(x / 1000).toFixed(1)} s`;
    case "s":
      return `${x.toFixed(2)} s`;
    case "share":
      return `${(x * 100).toFixed(1)} %`;
    case "usd":
      return `$${x.toFixed(x < 0.1 ? 4 : 2)}`;
    default:
      return Number.isInteger(x) ? String(x) : x.toFixed(2);
  }
};

const ci = (c: [number, number] | null | undefined, kind: Kind) => (c ? `${fmt(c[0], kind)} – ${fmt(c[1], kind)}` : "–");

const td = (...c: Child[]) => h("td", {}, ...c);

const HEAD = ["Measure", "n", "Mean", "SD", "95% CI of the mean", "Median", "Min", "Max"];

function descRow(label: string, d: Desc | null | undefined, kind: Kind, note?: string): HTMLElement {
  const name = note ? h("span", {}, label, " ", h("span", { class: "meta" }, note)) : label;
  if (!d) return h("tr", {}, td(name), ...HEAD.slice(1).map(() => td("–")));
  return h("tr", {}, td(name), td(String(d.n)), td(fmt(d.mean, kind)), td(fmt(d.sd, kind)), td(ci(d.ci95, kind)),
    td(fmt(d.median, kind)), td(fmt(d.min, kind)), td(fmt(d.max, kind)));
}

const table = (head: string[], rows: HTMLElement[]) =>
  h("table", { class: "results stats" }, h("thead", {}, h("tr", {}, ...head.map((x) => h("th", {}, x)))), h("tbody", {}, ...rows));

/** The statistics section of the batch view. */
export function batchStats(b: Batch): HTMLElement {
  const s = b.summary;
  if (s.stats_version == null) {
    return h("p", { class: "meta" }, b.status === "running"
      ? "Statistics appear after the first episode."
      : "This batch has no statistics yet; reload the page (the gateway computes them from the episode logs).");
  }
  const n = s.episodes;
  const parts: Child[] = [h("h3", {}, `Statistics over ${n} finished episode${n === 1 ? "" : "s"}`)];
  if (!n) return h("section", {}, ...parts, h("p", { class: "meta" }, "No finished episode yet."));

  // ---- outcome
  const success = h("tr", {},
    td("Success"), td(String(n)), td(fmt(s.success_rate, "share")), td("–"), td(ci(s.success_ci95, "share"), " ", h("span", { class: "meta" }, "Wilson")),
    td(`${s.successes} of ${n}`), td("–"), td("–"));
  const outcome = [success];
  if (s.progress) outcome.push(descRow("Progress", s.progress, "share", "(milestones / total)"));
  outcome.push(descRow("Time to success", s.time_to_success_ms, "ms", "(solved episodes)"));
  outcome.push(descRow("Episode time", s.time_ms, "ms"));
  if (s.milestones || (s.hits?.max ?? 0) > 0) outcome.push(descRow("Hits", s.hits, "count"));
  if (!s.milestones || (s.deaths?.max ?? 0) > 0) outcome.push(descRow("Deaths", s.deaths, "count"));
  outcome.push(descRow("Time pressing keys", s.held_share, "share", "(share of the episode)"));
  parts.push(h("h3", {}, "Outcome"), table(HEAD, outcome));

  // ---- milestones
  const m = s.milestones;
  if (m) {
    const rows = m.reached.map((r) => h("tr", {},
      td(`M${r.k}${r.k === m.total ? " (goal)" : ""}`), td(`${r.episodes} of ${n}`), td(fmt(r.share, "share")),
      td(fmt(r.time_ms?.median, "ms")), td(fmt(r.time_ms?.mean, "ms")),
      td(r.time_ms ? `${fmt(r.time_ms.min, "ms")} – ${fmt(r.time_ms.max, "ms")}` : "–")));
    parts.push(
      h("h3", {}, "Milestones"),
      table(["Milestone", "Reached in", "Share", "Time to reach: median", "Mean", "Range"], rows),
      h("p", { class: "meta" }, "Episodes that ended with ",
        ...m.ended_with.flatMap((c, j) => [j ? " · " : "", h("strong", {}, String(c)), ` × ${j}`]), " milestones."),
    );
  }

  // ---- agent
  const a = s.model;
  if (a) {
    const lat = a.latency_s;
    parts.push(
      h("h3", {}, "Model calls"),
      table(HEAD, [
        descRow("Calls per episode", a.calls_per_episode, "count"),
        descRow("Images per call", a.images_per_call, "count", "(mean per episode)"),
        descRow("Cost per episode", a.cost_usd_per_episode, "usd"),
      ]),
      table(["Calls", "Invalid answers", "Failed calls", "Latency: mean", "Median", "p90", "Max", "Tokens per call (in / out)", "Total cost"], [
        h("tr", {}, td(String(a.calls)), td(fmt(a.invalid_share, "share")), td(String(a.failed_calls)),
          td(fmt(lat.mean, "s")), td(fmt(lat.median, "s")), td(fmt(lat.p90, "s")), td(fmt(lat.max, "s")),
          td(`${Math.round(a.prompt_tokens_per_call)} / ${Math.round(a.completion_tokens_per_call)}`), td(fmt(a.cost_usd_total, "usd"))),
      ]),
    );
  }
  parts.push(
    h("p", { class: "meta" },
      "Aborted episodes are left out. SD: sample standard deviation. 95% CI of the mean: bootstrap (2000 resamples); for the success rate a Wilson interval. ",
      "With few episodes the intervals are wide: they show how far the mean could move with other seeds. Latency: wall-clock time of each model call, over all calls."),
    h("button", { class: "secondary", onclick: () => downloadCsv(b) }, "Download episodes as CSV"),
  );
  return h("section", {}, ...parts);
}

function downloadCsv(b: Batch): void {
  const m = b.summary.milestones?.total ?? b.milestones_total ?? 0;
  const med = (xs: number[] | undefined) => {
    if (!xs?.length) return "";
    const s = [...xs].sort((x, y) => x - y);
    const k = (s.length - 1) / 2;
    return String((s[Math.floor(k)] + s[Math.ceil(k)]) / 2);
  };
  const head = ["batch", "agent", ...Object.keys(b.params ?? {}), "task", "run", "seed", "reason", "success", "time_s", "progress", "hits", "deaths",
    ...Array.from({ length: m }, (_, i) => `m${i + 1}_s`), "calls", "invalid_calls", "failed_calls", "latency_median_s",
    "images_per_call", "prompt_tokens", "completion_tokens", "cost_usd", "held_share", "lag_events"];
  const rows = b.episodes.map((e) => [
    b.id, b.agent, ...Object.values(b.params ?? {}).map(String), b.task, e.run, e.seed, e.reason, e.success, e.time_ms / 1000, e.progress ?? "", e.hits ?? "", e.deaths,
    ...Array.from({ length: m }, (_, i) => {
      const t = e.milestone_ticks?.[String(i + 1)];
      return t == null ? "" : t / 60;
    }),
    e.calls ?? "", e.invalid_calls ?? "", e.failed_calls ?? "", med(e.latencies_s), e.images_per_call ?? "",
    e.prompt_tokens ?? "", e.completion_tokens ?? "", e.cost_usd ?? "", e.held_share ?? "", e.lag_events,
  ]);
  const esc = (v: unknown) => {
    const t = String(v);
    return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
  };
  const csv = [head, ...rows].map((r) => r.map(esc).join(",")).join("\n") + "\n";
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${b.id}_episodes.csv`;
  link.click();
  URL.revokeObjectURL(url);
}
