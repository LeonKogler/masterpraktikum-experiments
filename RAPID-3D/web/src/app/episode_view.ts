// One episode of an agent batch, in detail (#/results/<batch>/<run>):
// - summary: result, time, how much of it the agent spent thinking and holding keys, calls, cost;
// - timeline: model calls (thinking, then acting on the answer), held keys, turns, frames, lag;
// - slider (and play button): the episode re-simulated from its log at any tick, next to the
//   last frame the agent had got by then and what it was doing;
// - every model call with its prompt as sent, including the images, and the answer.
// Everything comes from the episode's log.json and frames/ (served by the gateway).

import { TICK_HZ, msOfTick } from "../platform/constants.ts";
import { Replayer } from "../platform/replay.ts";
import { FrameRenderer } from "../platform/renderer.ts";
import { TASKS } from "../tasks/index.ts";
import { batchFile, seconds } from "./agent_runs.ts";
import { type Child, h, s } from "./dom.ts";
import { type Call, type Ev, type Parsed, parseEpisode } from "./episode_data.ts";

const sec = (tick: number) => `${(msOfTick(tick) / 1000).toFixed(2)} s`;
const pct = (x: number) => `${Math.round(x * 100)} %`;
const KEY_COLORS = ["#d9822b", "#8f6fd6", "#2fa3a3", "#c9568a", "#7ba33b", "#b38f2f", "#4f86c6", "#a35a3b"];

function summary(p: Parsed): HTMLElement {
  const total = Math.max(1, p.endTick);
  const think = p.calls.reduce((a, c) => a + (c.answerTick - c.frameTick), 0) + p.pending.reduce((a, [, t]) => a + (p.endTick - t), 0);
  const held = p.segments.reduce((a, g) => a + (g.to - g.from), 0);
  const lat = p.calls.map((c) => c.ev.latency_s as number).filter((x) => typeof x === "number").sort((a, b) => a - b);
  const cost = p.calls.reduce((a, c) => a + ((c.ev.cost_usd as number) || 0), 0);
  const valid = p.calls.filter((c) => c.ev.valid).length;
  const rows: [string, string][] = [
    ["Result", `${String(p.end?.reason ?? "running").replace("_", " ")} after ${seconds(msOfTick(p.endTick))}`],
    ["Keys held", `${pct(held / total)} of the time`],
  ];
  if (p.milestonesTotal) {
    const at = p.milestones.map((m) => `${m.k} at ${sec(m.tick)}`).join(", ");
    rows.push(["Progress", `${p.milestones.length} of ${p.milestonesTotal} milestones${at ? ` (${at})` : ""}`]);
    const by = new Map<string, number>();
    for (const x of p.hits) by.set(x.hazard, (by.get(x.hazard) ?? 0) + 1);
    rows.push(["Hits", p.hits.length ? `${p.hits.length} (${[...by].map(([k, n]) => `${n} ${k}`).join(", ")})` : "0"]);
  }
  if (p.calls.length) {
    rows.push(
      ["Thinking (a model call in flight)", `${pct(think / total)} of the time`],
      ["Acting (an answer's actions running)", `${pct(p.acting / total)} of the time · idle ${pct(1 - p.acting / total)}`],
      ["Model calls", `${p.calls.length}, ${valid} valid`],
      ["Latency", `mean ${(lat.reduce((a, b) => a + b, 0) / lat.length).toFixed(2)} s · median ${lat[Math.floor(lat.length / 2)].toFixed(2)} s · max ${lat[lat.length - 1].toFixed(2)} s`],
      ["Cost", `${cost.toFixed(4)} $`],
    );
  }
  rows.push(["Frames · acts · lag events", `${p.frames.size}${p.sampled ? ` (+ ${p.sampled} taken in the background, not saved unless sent)` : ""} · ${p.acts.length} · ${p.lags.length}`]);
  if (p.config) rows.push(["Agent", `${String(p.config.model)} · budget ${String(p.config.budget_ms)} ms · ${String(p.config.mode)}`]);
  return h("dl", { class: "facts" }, ...rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
}

/** The timeline as SVG; `seek` is called with a tick when it is clicked or dragged. */
function timeline(p: Parsed, seek: (tick: number) => void, openCall: (n: number) => void) {
  const W = 1100, L = 92, R = 12, LANE = 30;
  const lanes = [...(p.calls.length ? ["Thinking", "Acting"] : []), "Keys", "Turns", "Frames"];
  const H = lanes.length * LANE + 34;
  const x = (t: number) => L + (t / Math.max(1, p.endTick)) * (W - L - R);
  const y = (lane: string) => lanes.indexOf(lane) * LANE + 4;
  const g: SVGElement[] = [];

  // time grid
  const totalS = msOfTick(p.endTick) / 1000;
  const step = totalS > 60 ? 10 : totalS > 20 ? 5 : totalS > 8 ? 2 : 1;
  for (let t = 0; t <= totalS + 1e-9; t += step) {
    const xx = x((t * 1000 * TICK_HZ) / 1000);
    g.push(s("line", { x1: xx, x2: xx, y1: 0, y2: H - 30, class: "grid" }));
    g.push(s("text", { x: xx, y: H - 16, class: "axis", "text-anchor": "middle" }, `${t} s`));
  }
  for (const lane of lanes) g.push(s("text", { x: 4, y: y(lane) + 17, class: "lane" }, lane));

  const bar = (lane: string, from: number, to: number, cls: string, label: string, title: string, onclick?: () => void) => {
    const w = Math.max(1.5, x(to) - x(from));
    const r = s("rect", { x: x(from), y: y(lane), width: w, height: LANE - 8, class: cls }, s("title", {}, title));
    if (onclick) r.addEventListener("click", (e) => (e.stopPropagation(), onclick()));
    g.push(r);
    if (label && w > label.length * 6.2 + 6) g.push(s("text", { x: x(from) + 4, y: y(lane) + 15, class: "barlabel" }, label));
  };

  for (const c of p.calls) {
    const lat = typeof c.ev.latency_s === "number" ? `${(c.ev.latency_s as number).toFixed(2)} s` : "";
    bar("Thinking", c.frameTick, c.answerTick, c.ev.valid ? "think" : "think invalid", `#${c.n} ${lat}`,
      `call ${c.n}: thinking ${sec(c.frameTick)} – ${sec(c.answerTick)} (${lat})${c.ev.valid ? "" : ` · invalid: ${String(c.ev.invalid_reason)}`}`, () => openCall(c.n));
    if (c.actFrom !== null && c.actTo !== null) {
      let acts = "";
      try {
        acts = JSON.stringify(JSON.parse(String(c.ev.answer).replace(/^```(json)?|```$/g, "").trim()).actions);
      } catch {
        acts = "";
      }
      bar("Acting", c.actFrom, c.actTo, "acting", acts, `call ${c.n}: acting ${sec(c.actFrom)} – ${sec(c.actTo)}: ${acts}`, () => openCall(c.n));
    }
  }
  for (const [, t] of p.pending) bar("Thinking", t, p.endTick, "think pending", "…", "thinking when the episode ended");

  const colors = new Map<string, string>();
  for (const seg of p.segments) {
    const k = seg.keys.join("+");
    if (!colors.has(k)) colors.set(k, KEY_COLORS[colors.size % KEY_COLORS.length]);
    const r = s("rect", { x: x(seg.from), y: y("Keys"), width: Math.max(1.5, x(seg.to) - x(seg.from)), height: LANE - 8, fill: colors.get(k) ?? "#888", rx: 2 },
      s("title", {}, `${k}: ${sec(seg.from)} – ${sec(seg.to)}`));
    g.push(r);
    if (x(seg.to) - x(seg.from) > k.length * 7 + 6) g.push(s("text", { x: x(seg.from) + 4, y: y("Keys") + 15, class: "barlabel" }, k));
  }
  for (const t of p.turns) {
    const xx = x(t.tick);
    g.push(s("path", { d: `M${xx},${y("Turns") + 2} l5,9 l-10,0 z`, class: "turn" }, s("title", {}, `${sec(t.tick)}: turn ${t.yaw}° / ${t.pitch}°`)));
    g.push(s("text", { x: xx, y: y("Turns") + 22, class: "small", "text-anchor": "middle" }, `${t.yaw > 0 ? "+" : ""}${t.yaw}°`));
  }
  for (const [id, t] of p.frames) {
    g.push(s("line", { x1: x(t), x2: x(t), y1: y("Frames") + 2, y2: y("Frames") + LANE - 8, class: "frame" }, s("title", {}, `frame ${id} at ${sec(t)}`)));
  }
  for (const t of p.lags) g.push(s("circle", { cx: x(t), cy: y("Frames") + 11, r: 4, class: "lag" }, s("title", {}, `lag at ${sec(t)}`)));
  for (const t of p.deaths) g.push(s("line", { x1: x(t), x2: x(t), y1: 0, y2: H - 30, class: "death" }, s("title", {}, `death at ${sec(t)}`)));
  for (const t of p.hits) g.push(s("line", { x1: x(t.tick), x2: x(t.tick), y1: 0, y2: H - 30, class: "death" }, s("title", {}, `hit (${t.hazard}, section ${t.section ?? "?"}) at ${sec(t.tick)}`)));
  for (const m of p.milestones) {
    g.push(s("line", { x1: x(m.tick), x2: x(m.tick), y1: 0, y2: H - 30, class: "milestone" }, s("title", {}, `milestone ${m.k} at ${sec(m.tick)}`)));
    g.push(s("text", { x: x(m.tick) + 3, y: H - 31, class: "small milestone-label" }, `M${m.k}`));
  }

  const cursor = s("line", { x1: L, x2: L, y1: 0, y2: H - 28, class: "cursor" });
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "timeline" }, ...g, cursor) as SVGSVGElement;
  const toTick = (ev: MouseEvent) => {
    const r = svg.getBoundingClientRect();
    const px = ((ev.clientX - r.left) / r.width) * W;
    return Math.round(((px - L) / (W - L - R)) * p.endTick);
  };
  let drag = false;
  svg.addEventListener("mousedown", (e) => ((drag = true), seek(toTick(e))));
  svg.addEventListener("mousemove", (e) => drag && seek(toTick(e)));
  window.addEventListener("mouseup", () => (drag = false));
  const setCursor = (tick: number) => {
    cursor.setAttribute("x1", String(x(tick)));
    cursor.setAttribute("x2", String(x(tick)));
  };
  const legend = h("p", { class: "legend" },
    ...(p.calls.length ? [h("span", { class: "sw think" }), " thinking (frame taken → answer) ", h("span", { class: "sw acting" }), " an answer's actions running ", h("span", { class: "sw invalid" }), " invalid answer  "] : []),
    ...[...colors].flatMap(([k, c]) => [h("span", { class: "sw", style: `background:${c}` }), ` ${k} `]),
    " ▲ turn  | frame sent to the agent",
    ...(p.milestonesTotal ? [h("span", { class: "sw hit" }), " hit ", h("span", { class: "sw milestone" }), " milestone reached"] : []),
  );
  return { el: h("div", {}, svg, legend), setCursor };
}

function promptCard(p: Parsed, c: Call, batchId: string, dir: string): HTMLDetailsElement {
  const frameUrl = (id: number) => batchFile(batchId, `${dir}/frames/${String(id).padStart(5, "0")}_t${p.frames.get(id)}.png`);
  const parts = (c.ev.prompt as { type: string; text?: string }[] | undefined) ?? [];
  const images = (c.ev.images as number[] | undefined) ?? [];
  const body: Child[] = [];
  let img = 0;
  for (let i = 0; i < parts.length; i++) {
    const part = parts[i];
    if (part.type === "text" && parts[i + 1]?.type === "image") {
      const id = images[img++];
      body.push(h("figure", {}, h("figcaption", {}, part.text ?? ""), h("a", { href: frameUrl(id), target: "_blank" }, h("img", { src: frameUrl(id), alt: `frame ${id}`, loading: "lazy" }))));
      i++;
    } else if (part.type === "image") {
      const id = images[img++];
      body.push(h("figure", {}, h("img", { src: frameUrl(id), alt: `frame ${id}`, loading: "lazy" })));
    } else {
      body.push(h("p", { class: "prompttext" }, part.text ?? ""));
    }
  }
  const lat = typeof c.ev.latency_s === "number" ? `${(c.ev.latency_s as number).toFixed(2)} s` : "–";
  const tokens = c.ev.prompt_tokens != null ? ` · ${String(c.ev.prompt_tokens)} → ${String(c.ev.completion_tokens)} tokens` : "";
  const cost = typeof c.ev.cost_usd === "number" ? ` · ${(c.ev.cost_usd as number).toFixed(5)} $` : "";
  const d = h("details", { class: `call ${c.ev.valid ? "" : "bad"}`, id: `call-${c.n}` },
    h("summary", {},
      h("b", {}, `Call ${c.n}`),
      ` · frame at ${sec(c.frameTick)} · answer at ${sec(c.answerTick)} (latency ${lat})${tokens}${cost} · `,
      c.ev.valid ? "valid" : h("span", { class: "error" }, `invalid: ${String(c.ev.invalid_reason)}`)),
    h("div", { class: "figs" }, ...body.filter((b) => b instanceof HTMLElement && b.tagName === "FIGURE")),
    ...body.filter((b) => !(b instanceof HTMLElement && b.tagName === "FIGURE")),
    h("p", { class: "meta" }, "Answer:"),
    h("pre", { class: "status" }, String(c.ev.answer ?? c.ev.error ?? "")),
  ) as HTMLDetailsElement;
  return d;
}

export function episodeView(app: HTMLElement, batchId: string, dir: string): () => void {
  let disposed = false;
  let raf = 0;
  let renderer: FrameRenderer | null = null;
  app.replaceChildren(h("p", {}, h("a", { href: `#/results/${batchId}` }, "← Batch")), h("p", {}, "loading …"));

  fetch(batchFile(batchId, `${dir}/log.json`))
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
    .then((events: Ev[]) => {
      if (disposed) return;
      const p = parseEpisode(events);
      const taskId = String(p.start?.task);
      const task = TASKS.get(taskId);

      // --- replay at the cursor
      const replayer = task ? new Replayer(task, events) : null;
      renderer = task ? new FrameRenderer() : null;
      const slider = h("input", { type: "range", min: "0", max: String(p.endTick), step: "1", value: "0", class: "scrub" }) as HTMLInputElement;
      const clock = h("span", { class: "clock" });
      const lastFrame = h("div", { class: "lastframe" });
      const doing = h("p", {});
      const stateBox = h("pre", { class: "status small" });
      const playBtn = h("button", {}, "▶ Play") as HTMLButtonElement;
      const speedSel = h("select", {}, ...["0.25", "0.5", "1", "2", "4"].map((v) => h("option", { value: v }, `${v}×`))) as HTMLSelectElement;
      speedSel.value = "1";
      let tick = 0;
      let current: number | null = null;
      const cards = new Map<number, HTMLDetailsElement>();

      const tl = timeline(p, (t) => seek(t), (n) => {
        const c = p.calls[n - 1];
        seek(c.frameTick);
        const card = cards.get(n);
        if (card) {
          card.open = true;
          card.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });

      const seek = (t: number) => {
        tick = Math.max(0, Math.min(p.endTick, Math.round(t)));
        slider.value = String(tick);
        tl.setCursor(tick);
        clock.textContent = `${sec(tick)} / ${sec(p.endTick)} · tick ${tick}`;
        if (replayer && renderer) {
          const ep = replayer.seek(tick);
          renderer.render(ep.world);
          stateBox.textContent = `state at this tick (never shown to the agent): ${JSON.stringify(ep.world.state())}`;
        }
        // last frame the agent had got
        let fid: number | null = null;
        let ft = -1;
        for (const [id, t2] of p.frames) if (t2 <= tick && t2 > ft) [fid, ft] = [id, t2];
        if (fid === null) lastFrame.replaceChildren(h("p", { class: "meta" }, p.frames.size ? "no frame taken yet" : "this agent takes no frames"));
        else {
          const url = batchFile(batchId, `${dir}/frames/${String(fid).padStart(5, "0")}_t${ft}.png`);
          const img = lastFrame.querySelector("img");
          if (img && img.getAttribute("src") === url) lastFrame.querySelector("figcaption")!.textContent = `frame ${fid}, taken at ${sec(ft)} (${((msOfTick(tick) - msOfTick(ft)) / 1000).toFixed(2)} s ago)`;
          else lastFrame.replaceChildren(h("figure", {}, h("img", { src: url, alt: `frame ${fid}` }), h("figcaption", {}, `frame ${fid}, taken at ${sec(ft)} (${((msOfTick(tick) - msOfTick(ft)) / 1000).toFixed(2)} s ago)`)));
        }
        // what the agent was doing
        const held = p.segments.find((g) => g.from <= tick && tick < g.to);
        const thinking = p.calls.find((c) => c.frameTick <= tick && tick < c.answerTick);
        const acting = p.calls.find((c) => c.actFrom !== null && c.actFrom <= tick && tick < (c.actTo ?? 0));
        const pend = p.pending.find(([, t2]) => t2 <= tick);
        const what: string[] = [];
        if (thinking) what.push(`thinking about frame ${thinking.frameId} (call ${thinking.n}) for ${((msOfTick(tick) - msOfTick(thinking.frameTick)) / 1000).toFixed(2)} s`);
        else if (pend) what.push(`thinking about frame ${pend[0]}; no answer before the end`);
        if (acting) what.push(`acting on the answer of call ${acting.n}`);
        doing.replaceChildren(h("b", {}, "Agent: "), what.join(" · ") || "idle", h("br", {}), h("b", {}, "Keys held: "), held ? held.keys.join(" + ") : "none");
        const n = thinking?.n ?? acting?.n ?? null;
        if (n !== current) {
          if (current !== null) cards.get(current)?.classList.remove("now");
          if (n !== null) cards.get(n)?.classList.add("now");
          current = n;
        }
      };
      slider.addEventListener("input", () => seek(Number(slider.value)));

      let playing = false;
      let last = 0;
      const loop = (now: number) => {
        if (!playing || disposed) return;
        const dt = (now - last) / 1000;
        last = now;
        const next = tick + dt * TICK_HZ * Number(speedSel.value);
        if (next >= p.endTick) {
          seek(p.endTick);
          playing = false;
          playBtn.textContent = "▶ Play";
          return;
        }
        seek(next);
        tick = next; // keep the fraction
        raf = requestAnimationFrame(loop);
      };
      playBtn.addEventListener("click", () => {
        playing = !playing;
        playBtn.textContent = playing ? "❚❚ Pause" : "▶ Play";
        if (playing) {
          if (tick >= p.endTick) seek(0);
          last = performance.now();
          raf = requestAnimationFrame(loop);
        }
      });

      const calls = p.calls.map((c) => {
        const card = promptCard(p, c, batchId, dir);
        cards.set(c.n, card);
        return card;
      });

      app.replaceChildren(
        h("p", {}, h("a", { href: `#/results/${batchId}` }, "← Batch"), "  ",
          h("a", { href: batchFile(batchId, `${dir}/log.json`), download: `${batchId}_${dir}_log.json` }, "download log.json")),
        h("h2", {}, `${String(p.start?.agent ?? "agent")} on ${taskId}, seed ${String(p.start?.seed)}`),
        h("p", { class: "meta" }, `${batchId} / ${dir}`),
        summary(p),
        h("h3", {}, "Timeline"),
        tl.el,
        h("div", { class: "row scrubrow" }, playBtn, speedSel, slider, clock),
        h("div", { class: "replay" },
          h("div", {}, h("p", { class: "meta" }, "Re-simulated from the log at this tick"), renderer ? h("div", { class: "view" }, renderer.canvas) : h("p", { class: "error" }, `task ${taskId} is not in this build`)),
          h("div", {}, h("p", { class: "meta" }, "Last frame the agent had got"), lastFrame, doing)),
        stateBox,
        ...(p.config?.system_prompt ? [h("details", { class: "call" }, h("summary", {}, h("b", {}, "System prompt")), h("pre", { class: "status" }, String(p.config.system_prompt)))] : []),
        ...(calls.length ? [h("h3", {}, `Model calls (${calls.length})`), h("p", { class: "meta" }, "Each call with the prompt as sent (images included) and the answer. The call at the slider's position is marked; click a bar in the timeline to open its call."), ...calls] : []),
      );
      seek(0);
    })
    .catch((e: Error) => {
      if (!disposed) app.replaceChildren(h("p", {}, h("a", { href: `#/results/${batchId}` }, "← Batch")), h("p", { class: "error" }, `Could not load the log: ${e.message}`));
    });

  return () => {
    disposed = true;
    cancelAnimationFrame(raf);
    renderer?.dispose();
  };
}
