"""Synchronous agent with the fast model of E0 (Gemma 4 31B @ ModelRun).

Look, think, then act for at most 1 s (E0 p90 0.76 s, rounded up to whole seconds), look again.
See rapid3d/vlm/sync_agent.py; sync_slow.py is the same agent with the slow model.
"""

from rapid3d.vlm.models import FAST
from rapid3d.vlm.sync_agent import make_sync_agent

DESCRIPTION = (f"Synchronous: look, think, act. {FAST.name}, at most {FAST.budget_ms} ms of actions per answer "
               f"(E0 p90 {FAST.e0_p90_s} s, rounded up). Needs OPENROUTER_API_KEY.")

play = make_sync_agent(FAST)
