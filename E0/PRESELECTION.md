# E0 pre-selection: how the 14 candidates were chosen

Before measuring, public data narrows ~120 vision models down to a short candidate list:
Artificial Analysis (AA) for quality (MMMU-Pro) and OpenRouter for speed and price per
provider. The plots only decide **who is measured**, not who wins; the measurement and the
rules are in `README.md`, the resulting candidates in `config.toml`.

Files: `data/` (raw downloads, flattened tables, candidate tables), `plots/`
(`api_selection`, `local_selection`), scripts `fetch_aa.sh`, `extract_aa.py`,
`fetch_openrouter.py`, `plot_selection.py`.

## Data and how to refresh it

**Artificial Analysis** (<https://artificialanalysis.ai/leaderboards/models>): one page has
every model variant (e.g. "GPT-6 Luna (Low)") with its MMMU-Pro score, list price, output
speed, time to first token and time to first *answer* token, plus the open-weights and
reasoning flags. No account is needed, the page carries the data.

**OpenRouter** (`fetch_openrouter.py`): the openrouter.ai model pages show, per provider,
the median and p90 time to first token, the median output speed (last week of real
OpenRouter traffic, mostly text prompts) and the price. The script reads the same public
endpoints the website uses, plus OpenRouter's own mapping from AA model names to OpenRouter
models. These endpoints are not the documented API and may change.

To refresh (from the repository root):

```bash
bash E0/scripts/fetch_aa.sh
python3 -I E0/scripts/extract_aa.py E0/data/raw/aa_leaderboard_models_<date>.html E0/data/aa_models_<date>.csv
python3 -I E0/scripts/fetch_openrouter.py E0/data/aa_models_<date>.csv <date>
uv run --no-project --with matplotlib python E0/scripts/plot_selection.py
```

(After a refresh, set `DATA`, `OR_DATA` and `AA_DATE` at the top of `plot_selection.py`.)
Cite as "Artificial Analysis and OpenRouter, accessed 2 Dec 2026".

What the data does **not** give us:
- **No latency for the small local models** (Qwen3.5 0.8B–4B, Gemma 4 E4B/12B, LFM3-VL-2B,
  MiniCPM-V). AA and OpenRouter only cover models a cloud provider serves. Only E0's own
  measurement on the Mac can settle it.
- **No MMMU-Pro score for Claude Haiku 5.5**, so it cannot appear in either plot.
- **AA latency is too slow for the fast decision**: it comes from text prompts on the
  average provider (Gemma 4 31B: 4.2 s on AA, 0.43 s on its fastest OpenRouter provider).
  So speed for non-reasoning models comes from OpenRouter.
- **OpenRouter latency hides thinking time**: for a reasoning model its first token is a
  thinking token (Inkling 2 Small: 0.7 s on OpenRouter, 40 s to its first answer on AA). So
  the time of reasoning models comes from AA's time to first *answer* token.

## API plot (`plots/api_selection.png`)

One plot for fast and slow candidates: MMMU-Pro (AA) vs. estimated time per call (log
scale), colour = estimated cost per call in four tiers: < 0.0005 €, 0.0005–0.001 €,
0.001–0.002 €, ≥ 0.002 €.

- **Circles: non-reasoning models, timed and priced as a fast call** (2,350 tokens in, 60
  out): OpenRouter median time to first token + 60 tokens at the provider's median speed. A
  model appears once per cost tier, at its fastest provider in that tier, so cheaper but
  slower providers are visible too.
- **Triangles: reasoning models, timed and priced as a slow call** (6,500 tokens in,
  thinking + 400 out). AA measures every reasoning effort separately, so the thinking
  tokens come from AA: (time to first answer token − time to first token without thinking)
  × output speed. For GPT-6 Luna: Low ≈ 110 thinking tokens (2.5 s vs. 1.5 s without
  thinking), Medium ≈ 400 (4.7 s), High ≈ 900 (8.9 s). The call is then timed and priced at
  each OpenRouter provider: first token + (thinking + 400 tokens) at that provider's speed,
  thinking tokens paid as output. Like the circles, a model appears once per cost tier. If
  AA hides the thinking and lists no non-reasoning variant (e.g. Gemini, Claude), or
  OpenRouter does not serve the model: AA's time, cheapest non-flex price, thinking not
  priced.
- **Step lines: one Pareto front per budget** (< 0.0005 €, < 0.001 €, < 0.002 €, any price),
  drawn in the colour of that budget. Read a front at 1 s for the best fast model within
  that budget, and at 10 s for the best slow model.
- Right: a zoom on the fast picks (numbered) and a key with all picks.

Rules (constants in `plot_selection.py`):
- **Fast picks:** every front point under 1 s, for each budget below the cap
  (< 0.0005 €, < 0.001 €, < 0.002 €). The estimate uses the median, not the p90, so the
  pre-selection is generous: measuring one more model costs little, missing the winner costs
  a lot.
- **No API copies of local models.** Qwen3.5 9B is also on OpenRouter (Together, 0.71 s,
  66.8, $0.0004), but there it is slower and worse than the other API picks and not cheaper,
  so it is measured locally only.
- **Slow picks:** for each budget below the cap, the best model under 10 s that beats the
  best fast pick (71.0). A slow model that is not better than the fast one cannot help it.
- **Fallback:** for each slow pick, the next faster slow model on the same front, in case the
  pick's measured p90 misses 10 s (the estimate is a median). One provider per slow model:
  the cheapest of its selected points.

**Fast picks (API):**

| # | Model | Provider | MMMU-Pro | Est. time | Cost per call | p90 first token |
|---|---|---|---|---|---|---|
| 1 | Gemma 4 31B | ModelRun | 70.3 | 0.43 s | $0.0018 (0.001–0.002 €) | 0.37 s |
| 2 | Qwen3.8 27B | ModelRun | 69.9 | 0.54 s | $0.0006 (0.0005–0.001 €) | 0.58 s |
| 3 | DeepSeek V4.1 Flash | Prime Intellect | 69.2 | 0.64 s | $0.0005 (< 0.0005 €) | 0.96 s |
| 4 | Qwen3.8 27B | Wafer | 69.9 | 0.68 s | $0.0003 (< 0.0005 €) | 0.87 s |
| 5 | Qwen3.6 35B A3B | CoreWeave | 71.0 | 0.69 s | $0.0003 (< 0.0005 €) | 1.39 s |

Just off the fronts: Qwen3.8 27B on Cerebras (69.9) is the fastest at 0.22 s but costs
≈ $0.0024 per call, over the cap (dark circle at the far left).

**Slow picks:**

| Model | Provider | MMMU-Pro | Thinking | Est. time | Cost per call | Status |
|---|---|---|---|---|---|---|
| GPT-6 Luna (Medium) | Google Vertex | 77.9 | ≈ 400 tokens | 7.7 s | $0.0011 (0.0005–0.001 €) | selected |
| GPT-6 Luna (Low) | Amazon Bedrock | 76.0 | ≈ 110 tokens | 5.1 s | $0.0010 (0.0005–0.001 €) | fallback |

Gemini 3.5 Flash-Lite (79.0, 5.9 s, ≈ $0.003 per call) is no longer measured: it costs more
than the cap. No reasoning model under 0.0005 € per call is both under 10 s and better
than 71.0.

**Fast reasoning modes.** On fast providers some reasoning modes of open models finish well
under 10 s, a few even near 1 s, but with the thinking tokens paid they all cost more than
the cap:

| Model (effort) | Provider | MMMU-Pro | Thinking | Est. time | Cost per call |
|---|---|---|---|---|---|
| Qwen3.8 27B (Low) | Cerebras | 73.8 | ≈ 690 | 1.1 s | $0.008 |
| Qwen3.8 27B (Medium) | Cerebras | 74.2 | ≈ 990 | 1.3 s | $0.009 |
| Gemma 4 31B (Reasoning) | ModelRun | 73.4 | ≈ 850 | 6.5 s | $0.006 |
| DeepSeek V4.1 Flash (High) | Baseten | 79.7 | ≈ 3,200 | 7.6 s | $0.013 |

They are 3–6× over the cap, and except for DeepSeek (High) only 2–3 points better than the
best fast pick. GPT-6.1 Terra and Claude Opus 5.5 cost 4–15× the cap.

**API cost of a fast model**, assuming about one fast call per second (90 calls per 90 s
episode) and E1 with 15 tasks × 25 seeds = 375 episodes:

| Fast pick | Per call | Per episode | E1 alone |
|---|---|---|---|
| Gemma 4 31B, ModelRun | $0.0018 | ≈ $0.16 | ≈ $61 |
| Qwen3.8 27B, ModelRun | $0.0006 | ≈ $0.06 | ≈ $21 |
| DeepSeek V4.1 Flash, Prime Intellect | $0.0005 | ≈ $0.05 | ≈ $17 |
| Qwen3.6 35B A3B, CoreWeave | $0.0003 | ≈ $0.03 | ≈ $10 |
| Qwen3.8 27B, Wafer | $0.0003 | ≈ $0.02 | ≈ $9 |

Gemma 4 31B alone would use more than the whole 50 € budget in E1. The cheapest tier keeps
models of nearly the same quality (69.2–71.0) at a sixth of its price.

## Local plot (`plots/local_selection.png`)

Open models that fit on the 16 GB Mac (≤ 14B total parameters at 4-bit, next to the
simulation), MMMU-Pro vs. active parameters. No latency data exists for them; fewer active
parameters mean faster decoding. Reasoning is off where AA lists both variants.

Rule: the whole Pareto front, plus Gemma 4 E4B and 12B as a second family, so that a family
effect is not mistaken for a size effect. The smallest models stay in because E0 picks the
highest quality under 1 s: if the larger models miss 1 s on the Mac, one of them wins.

| Model | MMMU-Pro | Why |
|---|---|---|
| Qwen3.5 9B | 66.8 | front |
| Qwen3.5 4B | 62.1 | front |
| Gemma 4 12B | 62.0 | second family |
| Gemma 4 E4B | 51.2 | second family |
| LFM3-VL-2B | 47.5 | front (AA lists it as a reasoning model) |
| MiniCPM-V 4.6 1.3B | 37.9 | front, fallback if larger models miss 1 s |
| Qwen3.5 0.8B | 25.7 | front, fallback if larger models miss 1 s |

## Assumptions to check

- **Tokens per frame ≈ 450** at 768×432. Own bench: Gemma ≈ 266 per image at any size;
  GPT-6.1 Terra ≈ 1,100 at 1280 px, so ≈ 400 at our size. Fast call = 3 frames + 1,000 text
  tokens in, 60 out. Slow call = 10 frames + 2,000 text tokens in, 400 out.
- **Thinking tokens are estimated from AA's speed test**, not from our game prompts. How
  long a model thinks depends on the task, so E0 measures it. Where AA hides the thinking
  and lists no non-reasoning variant, the thinking is not priced at all.
- **Score and time use the same reasoning setting.** Fast candidates use AA's
  *non-reasoning* MMMU-Pro score (e.g. Qwen3.8 27B 69.9, not the 76.3 it reaches at xhigh)
  and a latency without thinking. Slow candidates use the score and the thinking tokens of
  the same effort (GPT-6 Luna: 77.9 and ≈ 400 thinking tokens at Medium, 76.0 and ≈ 110 at
  Low). Exception: AA lists LFM3-VL-2B only as a reasoning model,
  so its 47.5 may be optimistic if we run it without thinking. E0 must switch reasoning off
  for fast candidates and check in the log that no reasoning tokens were produced; a model
  that cannot switch it off is measured with its thinking time.
- **One plot, two kinds of call.** Circles and triangles share the axes but estimate
  different calls (fast vs. slow). A non-reasoning model is only judged as a fast model, a
  reasoning model only as a slow model.
- **OpenRouter numbers come from mostly text traffic**, not our image prompts; the real p90
  with images is what E0 measures.
- **1.15 $/€** is assumed.

## Open points (your call)

- **Claude Haiku 5.5** has no AA MMMU-Pro score. Leave it out, or add it by hand with a
  different quality source.
- **Qwen3.5 2B** (proposal list) drops out: LFM3-VL-2B has the same size and scores higher.
- **GPT-6 Luna** (non-reasoning) is at 1.4 s on OpenRouter (OpenAI is its only provider),
  so it cannot reach p90 < 1 s as a fast model.
- **API fast models and the budget.** Even the cheapest API fast model costs ≈ $9–10 for
  E1, and E2 with three modes several times that. If a local model makes p90 < 1 s, it
  should be the fast model; if none does, one of the < 0.0005 € models is the only API
  option that fits the budget, and probably only for some experiments.
- **Not on AA, could be added by hand:** GameDojo-4B (Qwen3.5-4B fine-tuned on game play,
  public weights, best real-time model in GameDojo).
