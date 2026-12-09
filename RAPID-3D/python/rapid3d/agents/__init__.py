"""The agents. Every module in this folder is one agent, named after its file
(random_agent.py -> "random_agent"). An agent module has:

    DESCRIPTION = "One line, shown in the web app."

    async def play(page, info) -> None:
        ...  # page.observe(), page.act(keys, yaw, pitch), page.log(event); see gateway.py

`info` is what page.reset returned (task id, sentence, keys, time limit, seed, speed, frame
size) plus "run" and "runs" (this episode's number in the batch, and the batch size).
`play` needs no code for the end of the episode: it is cancelled on success or at the time
limit. It runs in the gateway's event loop, so it must not block: use async clients for model
calls, or `await asyncio.to_thread(...)` around blocking ones.

Files starting with "_" are not agents. The folder is read again, and changed modules are
reloaded, every time the agent list is asked for or a batch starts, so a new or edited agent
needs no restart of the server.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any


@dataclass
class AgentInfo:
    name: str
    description: str
    play: Callable[[Any, dict], Awaitable[None]] | None
    error: str | None = None          # why the module cannot be used, if it cannot

    def public(self) -> dict:
        return {"name": self.name, "description": self.description, "error": self.error}


def discover() -> dict[str, AgentInfo]:
    """All agents in this folder, by name, freshly (re)loaded."""
    importlib.invalidate_caches()
    out: dict[str, AgentInfo] = {}
    for m in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if m.name.startswith("_"):
            continue
        full = f"{__name__}.{m.name}"
        try:
            mod = importlib.reload(sys.modules[full]) if full in sys.modules else importlib.import_module(full)
            play = getattr(mod, "play", None)
            if not inspect.iscoroutinefunction(play):
                raise TypeError("no `async def play(page, info)`")
            desc = getattr(mod, "DESCRIPTION", None) or (mod.__doc__ or "").strip().split("\n")[0]
            out[m.name] = AgentInfo(m.name, desc, play)
        except Exception as e:  # a broken agent file must not break the list
            out[m.name] = AgentInfo(m.name, "", None, f"{type(e).__name__}: {e}")
    return out
