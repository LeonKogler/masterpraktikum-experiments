"""Asynchronous agent with the slow model of E0 (GPT-6 Luna, medium reasoning, @ Google Vertex).

The model thinks while the actions run; chunks of at most 4 s, as in sync_slow.py.
See rapid3d/vlm/async_agent.py; async_fast.py is the same agent with the fast model.
"""

from rapid3d.vlm.async_agent import make_async_agent
from rapid3d.vlm.models import SLOW

DESCRIPTION = (f"Asynchronous: thinks while acting. {SLOW.name}, chunks of at most {SLOW.budget_ms} ms "
               f"(same budget as sync_slow). Needs OPENROUTER_API_KEY.")

play = make_async_agent(SLOW)
