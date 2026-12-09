"""Synchronous agent with the slow model of E0 (GPT-6 Luna, medium reasoning, @ Google Vertex).

Look, think, then act for at most 4 s (E0 p90 3.40 s at 3 frames, rounded up to whole seconds),
look again. See rapid3d/vlm/sync_agent.py; sync_fast.py is the same agent with the fast model.
"""

from rapid3d.vlm.models import SLOW
from rapid3d.vlm.sync_agent import make_sync_agent

DESCRIPTION = (f"Synchronous: look, think, act. {SLOW.name}, at most {SLOW.budget_ms} ms of actions per answer "
               f"(E0 p90 {SLOW.e0_p90_s} s at 3 frames, rounded up). Needs OPENROUTER_API_KEY.")

play = make_sync_agent(SLOW)
