"""Shared code of the VLM agents: the models picked in E0 (models.py), the OpenRouter client
(openrouter.py), the prompts (prompts.py, prompts/*.txt), E0-style action lists (actions.py)
and the agent loops (sync_agent.py). None of this is part of the benchmark itself: the
platform only knows page.observe/act/log (gateway.py).
The agents themselves are thin files in rapid3d/agents/.

Unlike the agent files, these modules are not reloaded while the server runs: restart
`rapid3d.serve` after changing them.
"""
