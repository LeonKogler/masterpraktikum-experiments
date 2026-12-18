"""The slow model of E0 (GPT-6 Luna, medium reasoning, @ Google Vertex), sync or async, with up to N
images per call spaced S seconds apart (options in rapid3d/vlm/ablation.py, loops in
rapid3d/vlm/sync_agent.py and async_agent.py). gemma4_31b.py is the same agent with the fast model.
"""

from rapid3d.vlm.ablation import PARAMS, canonical as CANONICAL, make_agent  # noqa: F401
from rapid3d.vlm.models import SLOW

DESCRIPTION = (f"{SLOW.name}: sync or async, up to N images per call spaced S s apart; "
               f"{SLOW.budget_ms} ms of actions per answer (E0 p90 {SLOW.e0_p90_s} s, rounded up). Needs OPENROUTER_API_KEY.")

play = make_agent(SLOW)
