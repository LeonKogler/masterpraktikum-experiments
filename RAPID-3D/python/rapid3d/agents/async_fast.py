"""Asynchronous agent with the fast model of E0 (Gemma 4 31B @ ModelRun).

The model thinks while the actions run; chunks of at most 1 s, as in sync_fast.py.
See rapid3d/vlm/async_agent.py; async_slow.py is the same agent with the slow model.
"""

from rapid3d.vlm.async_agent import make_async_agent
from rapid3d.vlm.models import FAST

DESCRIPTION = (f"Asynchronous: thinks while acting. {FAST.name}, chunks of at most {FAST.budget_ms} ms "
               f"(same budget as sync_fast). Needs OPENROUTER_API_KEY.")

play = make_async_agent(FAST)
