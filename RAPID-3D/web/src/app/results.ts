// Human-baseline results: every finished human episode is sent to the gateway
// (POST /api/results, written to runs/human/) and a short summary is kept in localStorage
// for the task list. If no gateway is running, the full log can still be downloaded.

import { type EpisodeEnd } from "../platform/episode.ts";
import { type LogEvent } from "../platform/log.ts";

export interface ResultSummary {
  participant: string;
  task: string;
  seed: number;
  end: EpisodeEnd;
  saved_at: string;
  /** Where the gateway stored the full log, or null if it was not reachable. */
  stored_as: string | null;
}

const STORE = "rapid3d.results";
const SETTINGS = "rapid3d.settings";

export interface Settings {
  participant: string;
  showClock: boolean;
  mouseDegPerPx: number;
  arrowDegPerS: number;
}

const DEFAULTS: Settings = { participant: "", showClock: false, mouseDegPerPx: 0.15, arrowDegPerS: 120 };

export function loadSettings(): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(SETTINGS) ?? "{}") };
  } catch {
    return { ...DEFAULTS };
  }
}

export function saveSettings(s: Settings): void {
  localStorage.setItem(SETTINGS, JSON.stringify(s));
}

export function loadResults(): ResultSummary[] {
  try {
    return JSON.parse(localStorage.getItem(STORE) ?? "[]");
  } catch {
    return [];
  }
}

export function resultsFor(participant: string, task: string): ResultSummary[] {
  return loadResults().filter((r) => r.participant === participant && r.task === task);
}

/** Next test seed this participant has not played on this task yet (seeds 1, 2, ...). */
export function nextSeed(participant: string, task: string): number {
  const played = new Set(resultsFor(participant, task).map((r) => r.seed));
  let s = 1;
  while (played.has(s)) s++;
  return s;
}

export async function storeResult(
  participant: string,
  task: string,
  seed: number,
  end: EpisodeEnd,
  log: readonly LogEvent[],
): Promise<ResultSummary> {
  const saved_at = new Date().toISOString();
  let stored_as: string | null = null;
  try {
    const res = await fetch("/api/results", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ participant, task, seed, end, saved_at, user_agent: navigator.userAgent, log }),
    });
    if (res.ok) stored_as = ((await res.json()) as { path: string }).path;
  } catch {
    stored_as = null;
  }
  const summary: ResultSummary = { participant, task, seed, end, saved_at, stored_as };
  localStorage.setItem(STORE, JSON.stringify([...loadResults(), summary]));
  return summary;
}

export function downloadJson(name: string, data: unknown): void {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
