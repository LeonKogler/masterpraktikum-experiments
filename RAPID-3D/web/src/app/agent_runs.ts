// Client for the gateway's agent API: the agents in python/rapid3d/agents/ and batches of
// their episodes (python/rapid3d/batch.py).

export type ParamValue = string | number;

/** One option of an agent (its PARAMS), chosen per batch. */
export interface AgentParam {
  name: string;
  label?: string;
  choices: ParamValue[];
  default: ParamValue;
}

export interface AgentEntry {
  name: string;
  description: string;
  /** Why the agent file cannot be used, if it cannot. */
  error: string | null;
  /** Not sent by servers from before agent options. */
  params?: AgentParam[];
}

export interface BatchEpisode {
  run: number;
  seed: number;
  dir: string;
  reason: "success" | "time_limit" | "aborted";
  tick: number;
  time_ms: number;
  success: boolean;
  deaths: number;
  /** Not in batches from before the reflex tasks. */
  hits?: number;
  progress?: number | null;
  frames: number;
  acts: number;
  agent_events: number;
  lag_events: number;
  // measures from the log (python/rapid3d/stats.py); missing in old batches until recomputed
  milestone_ticks?: Record<string, number>;
  held_share?: number | null;
  frames_sampled?: number;
  calls?: number;
  invalid_calls?: number;
  failed_calls?: number;
  latencies_s?: number[];
  images_per_call?: number | null;
  prompt_tokens?: number;
  completion_tokens?: number;
  reasoning_tokens?: number;
  cost_usd?: number;
}

/** n, mean, sd, median, min, max and a 95% bootstrap interval of the mean. */
export interface Desc {
  n: number;
  mean: number;
  sd: number | null;
  median: number;
  min: number;
  max: number;
  ci95: [number, number] | null;
}

export interface BatchSummary {
  episodes: number;
  successes: number;
  success_rate: number | null;
  mean_time_to_success_ms: number | null;
  median_time_to_success_ms: number | null;
  mean_deaths: number | null;
  mean_hits?: number | null;
  mean_progress?: number | null;
  // since stats_version 1
  stats_version?: number;
  success_ci95?: [number, number] | null;
  time_to_success_ms?: Desc | null;
  progress?: Desc | null;
  hits?: Desc | null;
  deaths?: Desc | null;
  time_ms?: Desc | null;
  milestones?: {
    total: number;
    reached: { k: number; episodes: number; share: number; time_ms: Desc | null }[];
    ended_with: number[];
  } | null;
  model?: {
    calls: number;
    calls_per_episode: Desc | null;
    invalid_share: number;
    failed_calls: number;
    latency_s: { n: number; mean: number | null; median: number | null; p90: number | null; max: number | null };
    images_per_call: Desc | null;
    prompt_tokens_per_call: number;
    completion_tokens_per_call: number;
    cost_usd_total: number;
    cost_usd_per_episode: Desc | null;
  } | null;
  held_share?: Desc | null;
}

export type BatchStatus = "running" | "done" | "stopped" | "failed" | "interrupted";

export interface Batch {
  id: string;
  agent: string;
  /** The agent's options for this batch ({} or missing if it has none). */
  params?: Record<string, ParamValue>;
  /** The sweep it belongs to, if any. */
  sweep?: string | null;
  milestones_total?: number | null;
  description: string;
  task: string;
  runs: number;
  seed: number;
  speed: number;
  status: BatchStatus;
  error: string | null;
  started: string;
  finished: string | null;
  current: { run: number; seed: number; started_wall: number } | null;
  episodes: BatchEpisode[];
  summary: BatchSummary;
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((body as { error?: string }).error ?? `HTTP ${r.status}`);
  return body as T;
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const listAgents = () => api<AgentEntry[]>("/api/agents");
export const listBatches = () => api<Batch[]>("/api/batches");
export const getBatch = (id: string) => api<Batch>(`/api/batches/${encodeURIComponent(id)}`);
export const startBatch = (b: { page_id: string; agent: string; task: string; runs: number; seed: number; params?: Record<string, ParamValue> }) =>
  api<{ id: string }>("/api/batches", post(b));
export const stopBatch = (id: string) => api<{ stopped: boolean }>(`/api/batches/${encodeURIComponent(id)}/stop`, { method: "POST" });
export const batchFile = (id: string, path: string) => `/api/batches/${encodeURIComponent(id)}/files/${path}`;

/** The agent with its options, e.g. "gemma4_31b (sync, frames 4, spacing_s 0.5)". */
export const agentLabel = (b: Pick<Batch, "agent" | "params">): string => {
  const p = Object.entries(b.params ?? {});
  return p.length ? `${b.agent} (${p.map(([k, v]) => (k === "mode" ? String(v) : `${k} ${v}`)).join(", ")})` : b.agent;
};

export const seconds = (ms: number | null | undefined): string => (ms == null ? "–" : `${(ms / 1000).toFixed(1)} s`);
export const percent = (x: number | null | undefined): string => (x == null ? "–" : `${Math.round(x * 100)} %`);

// ---- sweeps (python/rapid3d/sweep.py): every combination of some options, on several tasks
export interface SweepItem {
  params: Record<string, ParamValue>;
  task: string;
  /** The batch id, once started. */
  batch: string | null;
  status: "waiting" | BatchStatus;
}

export interface Sweep {
  id: string;
  agent: string;
  description: string;
  grid: Record<string, ParamValue[]>;
  tasks: string[];
  runs: number;
  seed: number;
  speed: number;
  status: BatchStatus;
  error: string | null;
  started: string;
  finished: string | null;
  /** Index of the running item. */
  current: number | null;
  items: SweepItem[];
  /** Only from getSweep: the batches of the started items. */
  batches?: Batch[];
}

export const listSweeps = () => api<Sweep[]>("/api/sweeps");
export const getSweep = (id: string) => api<Sweep>(`/api/sweeps/${encodeURIComponent(id)}`);
export const startSweep = (b: { page_id: string; agent: string; tasks: string[]; grid: Record<string, ParamValue[]>; runs: number; seed: number }) =>
  api<{ id: string; items: number }>("/api/sweeps", post(b));
export const stopSweep = (id: string) => api<{ stopped: boolean }>(`/api/sweeps/${encodeURIComponent(id)}/stop`, { method: "POST" });

/** The options only, e.g. "sync, frames 4, spacing_s 0.5" ("–" without options). */
export const paramsLabel = (p: Record<string, ParamValue> | undefined): string => {
  const e = Object.entries(p ?? {});
  return e.length ? e.map(([k, v]) => (k === "mode" ? String(v) : `${k} ${v}`)).join(", ") : "–";
};
