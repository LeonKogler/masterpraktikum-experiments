"""The two models picked in E0 (E0/results/summary.md, E0/config.toml), called as in E0.

The action budget of the synchronous agents is each model's E0 p90 latency rounded up to whole
seconds. With an answer about as long as the budget, thinking and acting take about equally
long, so the agent is idle (thinks while pressing nothing) for roughly half the time. The
asynchronous agents are meant to use the same budgets per action chunk, so the two modes differ
only in the idle time.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelSpec:
    name: str
    model: str            # OpenRouter model id
    provider: str         # pinned provider endpoint, no fallbacks
    reasoning: str        # OpenRouter reasoning effort ("none" = off)
    max_tokens: int       # includes thinking tokens
    e0_p90_s: float       # E0 p90 latency with 3 frames
    e0_setting: str       # which E0 setting that p90 comes from
    temperature: float = 0.0

    @property
    def budget_ms(self) -> int:
        """Action budget of a synchronous turn: E0 p90 rounded up to whole seconds."""
        return math.ceil(self.e0_p90_s) * 1000


FAST = ModelSpec(
    name="Gemma 4 31B @ ModelRun", model="google/gemma-4-31b-it", provider="modelrun/fp4",
    reasoning="none", max_tokens=400,
    e0_p90_s=0.76, e0_setting="single-model prompt, 3 frames (E0 run 20261202-184202_openrouter)",
)

SLOW = ModelSpec(
    name="GPT-6 Luna (Medium) @ Google Vertex", model="openai/gpt-6-luna", provider="google-vertex/global",
    reasoning="medium", max_tokens=4000,
    e0_p90_s=3.40, e0_setting="slow-worker prompt, 3 frames (E0 run 20261202-184202_openrouter); "
                              "at 10 frames the p90 was 5.15 s",
)
