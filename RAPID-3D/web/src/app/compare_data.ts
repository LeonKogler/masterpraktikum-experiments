// Comparing batches (a sweep, or batches picked in the results view): grouped by setting
// (agent + options), with each setting's result per task, the mean over the tasks and a paired
// comparison with the best setting on the same seeds. No DOM, so Node tests can use it.

import { type Batch, type BatchEpisode, type ParamValue, agentLabel, paramsLabel } from "./agent_runs.ts";

/** The score of an episode: its progress (share of milestones), or 0/1 for success in a task
 *  without milestones. Aborted episodes have none. */
export function score(e: BatchEpisode): number | null {
  if (e.reason === "aborted") return null;
  if (e.progress != null) return e.progress;
  return e.success ? 1 : 0;
}

const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);

/** Seeded random numbers (mulberry32), so intervals do not change between views. */
function rng(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const quantile = (sorted: number[], q: number) => {
  const pos = (sorted.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
};

/** 95% percentile-bootstrap interval of the mean (2000 resamples, fixed seed). */
export function bootstrapCi(xs: number[], reps = 2000, seed = 1): [number, number] | null {
  if (!xs.length) return null;
  if (xs.every((x) => x === xs[0])) return [xs[0], xs[0]];
  const r = rng(seed);
  const means: number[] = [];
  for (let k = 0; k < reps; k++) {
    let s = 0;
    for (let i = 0; i < xs.length; i++) s += xs[Math.floor(r() * xs.length)];
    means.push(s / xs.length);
  }
  means.sort((a, b) => a - b);
  return [quantile(means, 0.025), quantile(means, 0.975)];
}

export interface Setting {
  key: string;
  label: string;
  agent: string;
  params: Record<string, ParamValue>;
  /** The batch of each task (the newest, if there are several). */
  byTask: Map<string, Batch>;
  /** Mean score per task, and their mean (each task weighs the same). */
  taskMeans: Map<string, number | null>;
  meanOverTasks: number | null;
  episodes: number;
  hits: number | null;
  latencyMedian: number | null;
  imagesPerCall: number | null;
  costPerEpisode: number | null;
  /** Paired with the best setting (same task and seed): mean difference of the score, 95% CI. */
  vsBest: { n: number; mean: number; ci: [number, number] | null } | null;
  complete: boolean;
}

const keyOf = (b: Batch) => `${b.agent}|${JSON.stringify(Object.entries(b.params ?? {}).sort())}`;

/** The settings of these batches, best first (highest mean score over the tasks; settings
 *  that miss a task come last). */
export function compareSettings(batches: Batch[]): { tasks: string[]; settings: Setting[] } {
  const tasks = [...new Set(batches.map((b) => b.task))];
  const agents = new Set(batches.map((b) => b.agent));
  const groups = new Map<string, Batch[]>();
  for (const b of batches) groups.set(keyOf(b), [...(groups.get(keyOf(b)) ?? []), b]);
  const settings: Setting[] = [...groups.entries()].map(([key, bs]) => {
    const byTask = new Map<string, Batch>();
    for (const b of [...bs].sort((x, y) => x.started.localeCompare(y.started))) byTask.set(b.task, b);
    const taskMeans = new Map(tasks.map((t) => {
      const b = byTask.get(t);
      return [t, b ? mean(b.episodes.map(score).filter((x): x is number => x !== null)) : null];
    }));
    const complete = tasks.every((t) => taskMeans.get(t) != null);
    const per = (f: (b: Batch) => number | null | undefined) =>
      mean([...byTask.values()].map(f).filter((x): x is number => x != null));
    const b0 = bs[0];
    return {
      key,
      label: agents.size > 1 ? agentLabel(b0) : paramsLabel(b0.params),
      agent: b0.agent,
      params: b0.params ?? {},
      byTask,
      taskMeans,
      meanOverTasks: complete ? mean([...taskMeans.values()] as number[]) : null,
      episodes: [...byTask.values()].reduce((n, b) => n + b.summary.episodes, 0),
      hits: per((b) => b.summary.mean_hits),
      latencyMedian: per((b) => b.summary.model?.latency_s.median),
      imagesPerCall: per((b) => b.summary.model?.images_per_call?.mean),
      costPerEpisode: per((b) => b.summary.model?.cost_usd_per_episode?.mean),
      vsBest: null,
      complete,
    };
  });
  settings.sort((a, b) => (b.meanOverTasks ?? -1) - (a.meanOverTasks ?? -1));
  const best = settings.find((s) => s.complete);
  if (best) {
    for (const s of settings) {
      if (s === best) continue;
      const diffs: number[] = [];
      for (const t of tasks) {
        const mine = s.byTask.get(t);
        const theirs = best.byTask.get(t);
        if (!mine || !theirs) continue;
        const bySeed = new Map(theirs.episodes.map((e) => [e.seed, score(e)]));
        for (const e of mine.episodes) {
          const a = score(e);
          const b = bySeed.get(e.seed);
          if (a != null && b != null) diffs.push(a - b);
        }
      }
      if (diffs.length) s.vsBest = { n: diffs.length, mean: mean(diffs)!, ci: bootstrapCi(diffs) };
    }
  }
  return { tasks, settings };
}
