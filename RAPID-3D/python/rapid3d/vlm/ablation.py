"""The VLM agents' options: mode (sync/async), number of images per call and their spacing in
time (frames.py). They are chosen per batch in the web app (or with --param in rapid3d.run)
and reach the agent as info["params"]; the agent files (agents/fast_agent.py, slow_agent.py) only
pick the model.
"""

from __future__ import annotations

from .async_agent import make_async_agent
from .frames import FrameSpec
from .models import ModelSpec
from .sync_agent import make_sync_agent

PARAMS = [
    {"name": "mode", "label": "Mode", "choices": ["sync", "async"], "default": "sync"},
    {"name": "frames", "label": "Images per call (max)", "choices": [1, 2, 3, 4, 6, 8, 10], "default": 3},
    # "turns": one image per model call (the newest and those of the last calls), as in the first agents
    {"name": "spacing_s", "label": "Spacing (s)", "choices": ["turns", 0.25, 0.5, 1, 2, 4], "default": "turns"},
]


def canonical(params: dict) -> dict:
    """With one image the spacing has no effect: all such settings are the same as "turns"."""
    return {**params, "spacing_s": "turns"} if params.get("frames") == 1 else params


def make_agent(spec: ModelSpec):
    """An agent `play(page, info)` that builds the sync or async agent of `spec` with the
    FrameSpec from info["params"] for this episode."""

    async def play(page, info: dict) -> None:
        p = info.get("params") or {}
        spacing = p.get("spacing_s", "turns")
        frames = FrameSpec(int(p.get("frames", 3)), None if spacing == "turns" else float(spacing))
        make = make_async_agent if p.get("mode") == "async" else make_sync_agent
        await make(spec, frames)(page, info)

    return play
