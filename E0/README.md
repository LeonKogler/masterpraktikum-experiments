# E0 – Model selection

E0 picks the **fast** and the **slow** VLM for E1–E3, by the proposal's rules:

- **fast model** = highest MMMU-Pro among candidates whose p90 latency is **< 1 s** and that
  give **≥ 95 % valid answers**;
- **slow model** = highest MMMU-Pro among candidates whose p90 latency is **< 10 s** and that
  cost **< 0.002 € per call**.

It has two steps:

1. **Pre-selection (done):** public data (Artificial Analysis for quality, OpenRouter for speed
   and price) narrows ~120 vision models down to 14 candidates. How and why: `PRESELECTION.md`,
   plots in `plots/`.
2. **Measurement (done, see Result below):** every candidate answers 50 real prompts on recorded game
   frames, on this laptop, and every call is logged. A summary script applies the rules.

## Quick start

Everything runs from this folder (`E0/`). Needs: macOS on Apple Silicon, [uv](https://docs.astral.sh/uv/),
an OpenRouter key, ~30 GB of free disk.

```bash
cd E0
uv sync                                          # 1. Python environment (versions pinned in uv.lock)
export OPENROUTER_API_KEY=...                    # 2. API key (already in ~/.zshrc on this machine)
uv run python scripts/download_models.py         # 3. local models, ~25 GB, resumes if interrupted
uv run python scripts/run_e0.py --dry-run        # 4. check: builds every request, calls nothing
```

**5. API candidates** (≈ 20 min, ≈ 0.25 USD):

```bash
uv run python scripts/run_e0.py --backend openrouter
```

**6. Local candidates** (≈ 10 min). Only Qwen3.5 0.8B and LFM3-VL-2B get the full 50 calls: they are the
only local models that came near 1 s in the smoke tests (below; 0.6 and 1.2 s at half size). Every
other local model took at least 1.6 s per call even at half size or gave no valid answer at all,
so it cannot pass the fast rule. The GPU should be busy with the 3D scene as in the real
experiments, so first start the scene in render-load mode, keep its browser tab visible, then run:

```bash
python3 scripts/capture_server.py --port 8766    # in a second terminal; then open
                                                 # http://localhost:8766/scene/test_room.html?load=1
uv run python scripts/run_e0.py --backend mlx --render-load --only "Qwen3.5 0.8B" --only "LFM3-VL-2B"
```

**7. Results:**

```bash
uv run python scripts/summarize_e0.py            # -> results/summary.md, summary.csv (the picks)
uv run python scripts/plot_results.py           # -> plots/e0_result.png, e0_latency.png (+ .pdf)
```

Single candidates can be run or repeated with `--only "<name>"` (names as in `config.toml`);
`--calls 1 --warmup 0` makes a quick smoke test (the summary skips runs with < 10 calls).
`--image-scale 0.5` sends the frames at half size (384×216) to see what resolution costs; the
summary lists such runs separately and applies the rules only to full-size runs.
`--as-role slow` calls the selected candidates as slow worker (slow-worker prompt, 3 and 10 frames;
`--images 10` for 10 only); the slow rule then checks them too.

## Result (run on 2 Dec 2026, ≈ 18:40 CET)

- **Fast model: Gemma 4 31B @ ModelRun**: p90 0.76 s, 50/50 valid, 0.80 € per 1000 calls at the
  price of 2 Dec (≈ 0.17 € since ModelRun's price cut, see ¹ below), MMMU-Pro 70.3. Also within the rule: Qwen3.8 27B @ ModelRun (p90 0.92 s, 69.9, 0.35 € per 1000 calls).
  Just above 1 s: Qwen3.6 35B A3B @ CoreWeave (1.18 s, 71.0) and Qwen3.8 27B @ Wafer (1.09 s).
  No local model passes (see the smoke tests below and the two full local runs).
- **Slow model: GPT-6 Luna (Medium) @ Google Vertex**: at 10 images p90 5.15 s, 0.62 € per 1000
  calls, MMMU-Pro 77.9, ≈ 230 thinking tokens per call.

Time per call (from sending the request until the whole answer is there), 50 measured calls per
setting; the mean is pulled up by single slow calls (DeepSeek: one call of 40 s), so the rules use
the p90. Prompt: `single` = single-model prompt (fast), `slow` = slow-worker prompt.

| Candidate | Prompt | Frames | Mean s | Median s | p90 s | Valid | € / 1000 calls | Rule |
|---|---|---|---|---|---|---|---|---|
| Gemma 4 31B @ ModelRun | single | 3 | 0.74 | 0.66 | 0.76 | 100 % | 0.80 ¹ | **fast pick** |
| Qwen3.8 27B @ ModelRun | single | 3 | 0.72 | 0.67 | 0.92 | 100 % | 0.35 | passes |
| Qwen3.8 27B @ Wafer | single | 3 | 0.95 | 0.83 | 1.09 | 98 % | 0.16 | no |
| Qwen3.6 35B A3B @ CoreWeave | single | 3 | 0.96 | 0.95 | 1.18 | 100 % | 0.16 | no |
| DeepSeek V4.1 Flash @ Prime Intellect | single | 3 | 1.99 | 1.11 | 1.84 | 98 % | 0.18 | no |
| LFM3-VL-2B (local) | single | 3 | 2.40 | 2.39 | 2.45 | 100 % | 0 | no |
| Qwen3.5 0.8B (local) | single | 3 | 1.60 | 1.25 | 3.45 | 20 % | 0 | no |
| LFM3-VL-2B (local, half-size frames) | single | 3 | 1.33 | 1.26 | 1.52 | 68 % | 0 | – |
| Qwen3.5 0.8B (local, half-size frames) | single | 3 | 0.83 | 0.64 | 0.82 | 46 % | 0 | – |
| GPT-6 Luna (Medium) @ Google Vertex | slow | 10 | 4.91 | 4.95 | 5.15 | 100 % | 0.62 | **slow pick** |
| GPT-6 Luna (Medium) @ Google Vertex | slow | 3 | 2.43 | 2.24 | 3.40 | 100 % | 0.28 | – |
| GPT-6 Luna (Low) @ Amazon Bedrock | slow | 10 | 3.57 | 3.50 | 4.47 | 100 % | 0.50 | passes |
| GPT-6 Luna (Low) @ Amazon Bedrock | slow | 3 | 2.66 | 2.63 | 3.56 | 100 % | 0.22 | – |
| Gemma 4 31B @ ModelRun ² | slow | 10 | 1.11 | 0.87 | 1.24 | 100 % | 0.35 | passes |
| Gemma 4 31B @ ModelRun ² | slow | 3 | 0.77 | 0.61 | 1.20 | 100 % | 0.14 | – |
| Qwen3.8 27B @ ModelRun ² | slow | 10 | 0.94 | 0.87 | 1.09 | 100 % | 0.77 | passes |
| Qwen3.8 27B @ ModelRun ² | slow | 3 | 0.80 | 0.63 | 0.86 | 100 % | 0.33 | – |

Rule: fast rows by the fast rule (p90 < 1 s, ≥ 95 % valid); slow-prompt rows by the slow rule at
10 frames (p90 < 10 s, < 2 € per 1000 calls), "–" = not checked by a rule.
¹ At the price of 2 Dec. ModelRun has since cut Gemma 4 31B's price (3 Dec: 0.125 $ / 0.34 $ per
million input / output tokens, before ≈ 0.75 $ / 1.00 $); with the same tokens this setting would
now cost ≈ 0.17 € per 1000 calls (computed, not measured), less than Qwen3.8 27B on ModelRun.
² Extra run on 3 Dec, see below.

Full table: `results/summary.md`. Figures for the report and the slides (`.png` and `.pdf`):
`plots/e0_result` (quality vs. measured p90 and cost, the counterpart of the pre-selection plot) and
`plots/e0_latency` (every call, one row per setting, with valid answers, cost and the rule verdict);
both show only the runs of 2 Dec. Runs: `runs/20261202-184202_openrouter`
(API, 0.19 USD), `runs/20261202-183353_mlx` and `runs/20261202-183724_mlx_scale0.5` (local),
`runs/20261203-134734_openrouter_asslow` (extra run, 0.09 USD).

### Extra run: the two fast picks as slow worker at 10 frames (3 Dec 2026, ≈ 13:50 CET)

Question: are Gemma 4 31B and Qwen3.8 27B (both @ ModelRun, reasoning off) much slower with 10
frames, and still cheap? They were called exactly like the GPT-6 Luna candidates: slow-worker
prompt at 3 and at 10 frames, interleaved, 2 warm-up + 50 measured calls each
(`run_e0.py --as-role slow`). The 3-frame calls are the baseline from the same time of day.

- **10 instead of 3 frames costs little time:** mean +0.34 s for Gemma (0.77 → 1.11 s) and +0.14 s
  for Qwen (0.80 → 0.94 s); p90 1.24 and 1.09 s. All 200 answers were valid.
- **Still cheap:** 0.35 € (Gemma, new price) and 0.77 € (Qwen) per 1000 calls at 10 frames.
- **Against GPT-6 Luna (Medium) at 10 frames** (mean 4.91 s, 0.62 € per 1000 calls): about 4–5 times
  faster at a similar or lower cost, but MMMU-Pro 70.3 / 69.9 instead of 77.9 and no reasoning.
  Both pass the slow rule; it takes the highest MMMU-Pro, so the slow pick stays GPT-6 Luna (Medium).
- With 10 frames both are just above the fast rule's 1 s at the p90 (with the slow-worker prompt;
  the single-model prompt with 10 frames was not measured).

## What is measured

| Candidates | Prompt | Images per call | Reasoning | Rule checked on |
|---|---|---|---|---|
| fast (2 of 7 local, 5 API) | single model, as in E1 (`prompts/system_single.txt`) | 3 | off | p90 < 1 s, ≥ 95 % valid |
| slow (2 API) | slow worker, as in E3 (`prompts/system_slow.txt`) | 3 and 10 | low / medium | 10 images: p90 < 10 s, < 0.002 € |

The slow candidates are measured at 3 and 10 images to see what the extra images cost; 10 is
the most any prompt uses.

- **Calls:** 2 warm-up calls (not counted) + 50 measured calls per candidate and setting.
  Measured call *k* uses frames *k, k+1, …*, so every call sees new images (identical requests
  would be answered from provider caches and look too fast).
- **Latency:** from sending the request until the whole answer is there, because the actions
  can only run once the complete JSON has arrived. API calls include the network.
- **Valid answer:** one JSON object of the right shape: 1–4 actions with known keys and positive
  durations (fast), or a non-empty subgoal (slow). A ```json fence or a `<think>` block around it
  is accepted but noted.
- **Cost:** what OpenRouter reports per call (`usage.cost`); local calls cost 0.
- **Order:** API candidates are interleaved call by call (a new random order each round), so
  changes in provider load hit all of them alike. Local models run one after another (only one
  fits in 16 GB).
- **Pinned:** API models to one OpenRouter provider endpoint (no fallbacks), local models to a
  Hugging Face commit, Python packages in `uv.lock`, decoding at temperature 0. Every run stores
  the config, package versions, machine and hashes of frames and prompts in `meta.json`.

## The test task and frames

The real tasks do not exist yet, so E0 uses a stand-in **test room**: a white room with a green
square on the floor ("Walk onto the green field on the floor."). Latency depends on how many
tokens go in and out, not on what the image shows, so frames of the real size (768×432) and look
are enough.

- `experiments/tasks/test_room/task.json`: room, goal, start, keys, time limit.
- `experiments/tasks/test_room/demo_move.json`: a scripted sequential run of 60 looks (a seeded
  random walk, written by `scripts/make_demo_run.py`): look → think 550–700 ms (pressing nothing)
  → turn and walk → look again. Its thinking times feed the timeline in the prompt.
- `experiments/scene/test_room.html`: three.js scene that plays the run and records one frame
  per look (`?save=1`, via `scripts/capture_server.py`), or just renders as GPU load (`?load=1`).
- `experiments/frames/test_room/`: the 60 recorded frames + `frames.json` (tick, age, position,
  thinking time and actions after each frame).
- `experiments/prompts/`: the two prompts and one filled-in example of each
  (`examples/test_room_*.md`, rebuilt with `uv run python scripts/build_prompt_examples.py`).

## Layout

```
E0/
├── README.md                this file
├── PRESELECTION.md          how the 14 candidates were chosen (data sources, rules, plots)
├── config.toml              candidates, settings and rules of the measurement  ← edit here
├── pyproject.toml, uv.lock  Python environment
├── scripts/
│   ├── run_e0.py            the measurement (API + local), writes runs/<run id>/
│   ├── summarize_e0.py      applies the rules, writes results/
│   ├── plot_results.py      result figures, writes plots/e0_*
│   ├── e0_prompts.py        builds the prompts and checks the answers (used by both)
│   ├── download_models.py   fetches the local models at their pinned commits
│   ├── build_prompt_examples.py, make_demo_run.py, capture_server.py   test-room data
│   └── fetch_aa.sh, extract_aa.py, fetch_openrouter.py, plot_selection.py   pre-selection
├── experiments/             test task, scene, 60 frames, prompts
├── runs/                    one folder per run: calls.jsonl (one line per call) + meta.json
├── results/                 summary of the runs (created by summarize_e0.py)
├── data/                    pre-selection data
├── plots/                   figures: pre-selection (api_, local_selection) and result (e0_result, e0_latency)
```

## Smoke tests already done (2 Dec 2026)

- **API:** one call per API setting: every pinned provider answered, reasoning was off for the
  fast candidates (0 thinking tokens) and on for GPT-6 Luna (≈ 120–180 thinking tokens), all 9
  answers were valid, together 0.004 USD (`runs/20261202-170616_openrouter`).
- **Local:** all 7 models, 5 calls each (+ 1 warm-up), at full and at half image size, without
  render load and partly while downloads ran (`runs/20261202-1753*`, `-1754*`, `-1819*`, `-1823*`):

  | Model | Full size: median s, valid | Half size: median s, valid | Main reason for invalid answers |
  |---|---|---|---|
  | Qwen3.5 0.8B | 1.23, 0/5 | 0.58, 3/5 | broken JSON (e.g. `]]` too early) |
  | MiniCPM-V 4.6 1.3B | 2.65, 0/5 | 1.58, 0/5 | answers in prose |
  | LFM3-VL-2B | 2.41, 5/5 | 1.19, 5/5 | – |
  | Gemma 4 E4B | 5.00, 2/5 | 4.54, 4/5 | broken JSON |
  | Qwen3.5 4B | 9.21, 0/5 | 6.66, 0/5 | explains first, then the JSON (100–230 tokens) |
  | Gemma 4 12B | 13.92, 0/5 | 13.91, 0/5 | flat action list / broken JSON |
  | Qwen3.5 9B | 12.58, 5/5 | 7.55, 5/5 | – |

  Most of the time goes into reading the ≈ 1,400–1,600 input tokens (Qwen3.5 9B: 9.3 of 12.6 s).
  Half size halves the image tokens, except for Gemma, which uses a fixed number per image.
  Only models up to ≈ 2B come near the 1 s limit on this laptop.
