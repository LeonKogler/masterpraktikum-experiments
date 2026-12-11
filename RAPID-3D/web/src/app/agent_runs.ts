// Client for the gateway's agent API: the agents in python/rapid3d/agents/ and batches of
// their episodes (python/rapid3d/batch.py).

export interface AgentEntry {
  name: string;
  description: string;
  /** Why the agent file cannot be used, if it cannot. */
  error: string | null;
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
}

export type BatchStatus = "running" | "done" | "stopped" | "failed" | "interrupted";

export interface Batch {
  id: string;
  agent: string;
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
export const startBatch = (b: { page_id: string; agent: string; task: string; runs: number; seed: number }) =>
  api<{ id: string }>("/api/batches", post(b));
export const stopBatch = (id: string) => api<{ stopped: boolean }>(`/api/batches/${encodeURIComponent(id)}/stop`, { method: "POST" });
export const batchFile = (id: string, path: string) => `/api/batches/${encodeURIComponent(id)}/files/${path}`;

export const seconds = (ms: number | null | undefined): string => (ms == null ? "–" : `${(ms / 1000).toFixed(1)} s`);
export const percent = (x: number | null | undefined): string => (x == null ? "–" : `${Math.round(x * 100)} %`);
