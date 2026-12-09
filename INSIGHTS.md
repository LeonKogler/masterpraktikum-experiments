# Insights – Master Thesis

Short notes on findings relevant to the thesis. Newest at the bottom.

---

## 2026-11-07 · Random actions already solve some tasks

- Random agents with no model and no logic reach the target on easy tasks.
- Doodle Jump 10_01 (score ≥ 200): solved by random-general and random-cua in every finished run (104–200 steps).
- 2048 01_01 (tile ≥ 32): solved by random-general and random-cua in every finished run (22–59 steps).
- 9 of 9 finished smoke runs succeeded; 3 runs stopped early were excluded.
- Implication: success on these tasks says little about model ability. Report a random baseline per task and judge models relative to it.
- Source: `GameWorld/results/random_baseline_smoke_*`

## 2026-11-07 · Fixed ~140 ms framework overhead per step

- With no thinking at all, the framework spends ~140–160 ms per step before an agent could even reason.
- Breakdown: screenshot ~135 ms, pause/resume ~12 ms, state read ~5 ms, logging ~6 ms, evaluation < 1 ms.
- The screenshot (CDP capture, resize to 1280×720, PNG write) is almost the whole cost.
- One step with a 100 ms action takes ~240 ms, i.e. at most ~4 actions per second.
- In paused mode this costs no game time, only wall-clock time.
- In a real-time setting this is an inherent bottleneck of the benchmark design: no agent can react faster than ~140 ms plus its own inference.
- Source: smoke-run logs plus a profiled 80-step Doodle Jump run.

## 2026-11-07 · Action latency via OpenRouter: ~0.7 s at best

- Setup: 1 screenshot (1280×720 PNG) + short Doodle Jump task in → one JSON action out. 16 model/provider endpoints, 5 measured requests each, reasoning off where allowed.
- Fastest: Gemma 4 26B and 31B, DeepSeek V4.1 Flash, Qwen 3.8 27B on Cerebras: ~0.65–0.8 s median per action.
- Small frontier models (Claude Haiku 5.5, GPT-6 Luna, Gemini 3.5 Flash-Lite, Seed 2.0 Mini): ~1.0–1.7 s.
- Gemini 3.8 Flash ~4 s: reasoning cannot be fully disabled, ~330 output tokens per action.
- GPT-6.1 Terra ~1.95 s vs GPT-6 Luna ~1.5 s (separate run, same setup). No GPT-6.1 Luna exists on OpenRouter yet.
- Network round trip to OpenRouter is only ~50–70 ms, so almost all latency is provider-side.
- With the ~140 ms framework overhead, a real-time agent gets at most ~1–1.2 actions per second.
- Same image costs 400 input tokens on Gemma but 1000–2000 on other models: image tokenization differs a lot.
- Provider choice matters as much as model choice: the same model varies several-fold across providers (OpenRouter live stats).
- Cheap fast endpoints get rate-limited upstream (429 on Baseten, Cerebras).
- Speed only: every endpoint returned a legal action, but action quality was not judged.
- Source: `latency_bench/results/20261107_131234/summary.md`

## 2026-11-07 · Past frames and resolution vs action latency

- Setup: Gemma 4 26B (NextBit) and GPT-6.1 Terra (OpenAI), 1–10 consecutive Doodle Jump frames, 5–10 requests per config.
- Terra: ~2.0 s with 1 frame → ~2.7 s with 10 full-res frames (11K tokens). Only ~66 ms extra per 1K input tokens; a ~1.9 s fixed cost dominates.
- Gemma: ~0.8 s with 1 frame → ~1.5–2.0 s with 10 frames. Much noisier than Terra.
- Adding the original prompt + taken action to every past frame doubles Gemma's tokens (+25% for Terra) but showed no consistent latency cost.
- Gemma charges a fixed ~266 tokens per image at any resolution: downscaling saves nothing there.
- Terra's image tokens scale with size (~1,100 at 1280 px, ~70 at 320 px). 10 frames with 320 px past frames: 2.1K instead of 11.4K tokens, ~5× cheaper, only ~0.3 s faster.
- Downscaling a single frame barely changes latency for either model: per-request overhead dominates, not image size.
- Provider noise is large: a 3.3 s Gemma result did not reproduce (1.5 s in a rerun). Repeat runs at different times before citing numbers.
- Implication: a few past frames are cheap in latency, so motion context is affordable; for Terra, downscale past frames for cost, not speed.
- Source: `latency_bench/results/context_20261107_140750/` (merged with `context_20261107_142220`)

## 2026-11-07 · Hardest GameWorld games and tasks

- Data: official trajectories (fine-control protocol, 400 steps), Qwen3.8-Flash-Next, Gemini-3.8-Flash, GPT-6.1-Terra, General + CUA = 6 runs per task.
- 50 of 170 tasks were never solved by any of the 6 runs; 35 were solved by all 6.
- Hardest games by mean progress: World's Hardest Game (7%), Flappy Bird (15%), Captain Callisto (32%), Restless Wing Syndrome (33%), Minecraft clone (34%), Rocket League 2D (34%), Fireboy & Watergirl (34%, 0 of 30 runs succeeded).
- World's Hardest Game levels 2–5 and Restless Wing 24_01/24_04: 0% progress in every run, even GPT-6.1-Terra.
- Flappy Bird: even 3 pipes (13_02) never reached; the paper blames frame-exact flap timing.
- Common thread: precise timing and fine control (Flappy Bird, World's Hardest Game, Geometry Dash, Chrome Dino 800) or long-horizon goals (Minecraft 20 logs, Monkey Mart 130 coins, Doodle Jump 10,000).
- Relevance: timing-critical games are where latency/real-time research can matter most.
- Source: `analysis/gameworld_task_difficulty.csv`

## 2026-11-07 · Fine-Control Protocol vs paper protocol

- Our local GameWorld is the `fine-control-400-steps-202608` branch (release `fine-control-2026-08`), same as the README leaderboard and HF trajectories.
- Changes vs paper: 400 instead of 100 steps; action durations shortened (default 400 → 100 ms, e.g. Flappy flap 400 → 100 ms, wait 1000 → 200 ms); no fixed post-action wait; per-step `frame_timing` logging.
- Roughly the same gameplay time per episode (~100 × 0.4 s ≈ 400 × 0.1 s ≈ 40 s), but 4× more decisions: tests control, not just planning.
- Scores are not comparable with the paper tables (e.g. paper best ~21% SR vs leaderboard 61% for GPT-6.1-Terra).
- Cost/latency: 4× more model calls per task, e.g. ~400 × 2 s ≈ 13 min of inference per task for Terra.
- Still paused during inference; no real-time switch in this branch.

## 2026-11-07 · Gemma 4 26B on World's Hardest Game, model-chosen durations

- Setup: computer-use, single frame, no memory, OpenRouter (NextBit), model picks each action's duration (0.05–2 s). 5 tasks × 400 steps.
- Result: 0/5 solved, 0% progress on every task. Same as all official runs on tasks 2–5; task 1 was solved only by Gemini-3.8-Flash CUA and GPT-6.1-Terra CUA.
- Level 1: Gemma pressed ArrowRight 400 times into a wall (0 deaths, never moved on). No memory + temperature 0 → same frame, same answer: a deterministic loop.
- Durations chosen are coarse round values (0.1, 0.2, 0.3, 0.5, 1.0 s), never above 1 s, and no diagonals were used.
- Longer holds gave 109–202 s of gameplay per episode vs ~40 s with the fixed 100 ms: more game time does not help without perception/planning.
- Format issue: Gemma first wrote the key into "action" (0/63 valid); needed explicit examples plus a lenient parser.
- ~1.6 s per step end to end (model ~0.7–1 s + action + framework).
- Source: `GameWorld/results/gemma4_whg_cua_duration_20261107_151802/`, adapter `agents/mm_agents/openrouter_computer_use/`

## 2026-11-07 · GPT-6.1 Terra solves World's Hardest Game level 1 (own agent)

- Setup: own OpenRouter computer-use adapter, Terra medium reasoning, model-chosen durations 0.05–0.2 s, history of 9 past frames (4 at 320 px, 5 at 160 px) each with the action taken, no GameWorld memory.
- Result: success in 72 steps with 1 death, 15 s of gameplay, 6.4 min wall clock, $0.23.
- Official runs on the same task: Terra CUA success in 276 steps (4 deaths), Gemini-3.8-Flash CUA 187 steps (2 deaths), the other four failed.
- Terra almost ignored the duration range: 71 of 72 actions at 0.2 s. It timed enemies with waits (12 waits) instead of shorter presses.
- Single run only; needs repeats before claiming the agent design is better.
- Source: `GameWorld/results/terra_whg01_headed_20261107_162520/`
