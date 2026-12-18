"""The fast model of E0 (Gemma 4 31B @ ModelRun, reasoning off), sync or async, with up to N images
per call spaced S seconds apart (options in rapid3d/vlm/ablation.py, loops in rapid3d/vlm/sync_agent.py
and async_agent.py). gpt6_luna.py is the same agent with the slow model.
"""

from rapid3d.vlm.ablation import PARAMS, canonical as CANONICAL, make_agent  # noqa: F401
from rapid3d.vlm.models import FAST

DESCRIPTION = (f"{FAST.name}: sync or async, up to N images per call spaced S s apart; "
               f"{FAST.budget_ms} ms of actions per answer (E0 p90 {FAST.e0_p90_s} s, rounded up). Needs OPENROUTER_API_KEY.")

play = make_agent(FAST)
