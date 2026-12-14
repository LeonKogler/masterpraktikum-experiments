"""The agents. Every module in this folder is one agent, named after its file
(random_agent.py -> "random_agent"). An agent module has:

    DESCRIPTION = "One line, shown in the web app."
    PARAMS = [{"name": "frames", "label": "Images per call", "choices": [1, 2, 4], "default": 2}]  # optional

    async def play(page, info) -> None:
        ...  # page.observe(), page.act(keys, yaw, pitch), page.log(event); see gateway.py

`info` is what page.reset returned (task id, sentence, keys, time limit, seed, speed, frame
size) plus "run" and "runs" (this episode's number in the batch, and the batch size) and
"params": the values of the agent's PARAMS chosen for the batch (defaults filled in; {} for
an agent without PARAMS). The web app shows one select per parameter. An optional
`CANONICAL(params) -> params` maps settings that behave the same to one of them (e.g. the
spacing with a single image), so a sweep runs them once.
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
    params: list[dict] | None = None  # the module's PARAMS: name, label, choices, default
    canonical: Callable[[dict], dict] | None = None   # the module's CANONICAL, if any

    def public(self) -> dict:
        return {"name": self.name, "description": self.description, "error": self.error,
                "params": self.params or []}

    def check_params(self, given: dict | None) -> dict:
        """The parameter values for a batch: `given`, checked against the choices, with the
        defaults filled in. Raises ValueError for an unknown parameter or value."""
        given = dict(given or {})
        out = {}
        for p in self.params or []:
            v = given.pop(p["name"], p["default"])
            match = [c for c in p["choices"] if c == v or str(c) == str(v)]
            if not match:
                raise ValueError(f"{p['name']} must be one of {p['choices']}, not {v!r}")
            out[p["name"]] = match[0]
        if given:
            raise ValueError(f"agent {self.name} has no parameter(s) {', '.join(given)}")
        return out


def params_tag(params: dict) -> str:
    """A short text for folder names and labels, e.g. "sync_frames4_spacing0.5"."""
    short = {"spacing_s": "spacing"}
    return "_".join(f"{v}" if k == "mode" else f"{short.get(k, k)}{v}" for k, v in params.items())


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
            params = getattr(mod, "PARAMS", None)
            if params is not None:
                for p in params:
                    if not {"name", "choices", "default"} <= set(p) or p["default"] not in p["choices"]:
                        raise TypeError(f"bad PARAMS entry {p!r}")
            out[m.name] = AgentInfo(m.name, desc, play, params=params, canonical=getattr(mod, "CANONICAL", None))
        except Exception as e:  # a broken agent file must not break the list
            out[m.name] = AgentInfo(m.name, "", None, f"{type(e).__name__}: {e}")
    return out
