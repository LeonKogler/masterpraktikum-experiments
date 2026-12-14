"""Several images per model call (the frame-count ablation), chosen in one of two ways:

- spaced in time: up to `count` images, `spacing_s` apart, the newest last:

      newest - (count-1)*spacing, ..., newest - spacing, newest

- per turn (spacing_s None, "turns" in the web app): the newest image and the images taken at
  the start of the last count-1 model calls, as in the first agents (with count 3 exactly
  their images). The gaps then depend on how long the model thinks; no background frames.

Past frames cannot be rendered afterwards, so a FrameBuffer takes frames in the background
(page.observe(sample=True)) every `sample_ticks` (a third of the spacing, at most 0.5 s) and
keeps the last few seconds. For a call, image k is the buffered frame closest to
newest - k*spacing; so the actual gaps differ from the spacing by at most about a third of
it, plus the page's answer time. The prompt gives every image's real age, so the model is never
misled by that. Near the start of an episode there are not enough past frames yet; then the
call gets fewer images ("count" is a maximum).

Background frames are not saved; the frames sent to the model are (page.save_frame), so the
episode view shows every prompt with its images.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass

TICK_HZ = 60


@dataclass(frozen=True)
class FrameSpec:
    count: int                # at most this many images per call, the newest included
    spacing_s: float | None   # time between two images; None: one image per turn (call)

    def __post_init__(self) -> None:
        if self.count < 1 or (self.spacing_s is not None and self.spacing_s <= 0):
            raise ValueError("count must be >= 1 and spacing_s > 0 or None")

    @property
    def per_turn(self) -> bool:
        return self.spacing_s is None

    @property
    def spacing_ticks(self) -> int:
        assert self.spacing_s is not None, "no spacing: one image per turn"
        return max(1, round(self.spacing_s * TICK_HZ))

    @property
    def sample_ticks(self) -> int:
        """How often the buffer takes a frame: a third of the spacing, at most 30 ticks."""
        return max(1, min(30, round(self.spacing_ticks / 3)))

    @property
    def spacing_ms(self) -> int:
        return round(self.spacing_ticks * 1000 / TICK_HZ)

    def public(self) -> dict:
        if self.per_turn:
            return {"count": self.count, "spacing_s": "turns", "sample_ticks": None}
        return {"count": self.count, "spacing_s": self.spacing_s, "sample_ticks": self.sample_ticks}


class FrameBuffer:
    """Takes frames in the background while used as `async with FrameBuffer(page, spec, speed)`
    (only for spaced images), and picks the images of a call (`pick`)."""

    def __init__(self, page, spec: FrameSpec, speed: float = 1):
        self.page, self.spec, self.speed = page, spec, speed
        self.frames: list = []                 # by tick
        self.turns: list = []                  # per turn: the frames of the last calls
        self._task: asyncio.Task | None = None

    async def __aenter__(self) -> FrameBuffer:
        if self.spec.count > 1 and not self.spec.per_turn:
            self._task = asyncio.create_task(self._run())
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task

    async def _run(self) -> None:
        while True:
            self.add(await self.page.observe(sample=True))
            await asyncio.sleep(self.spec.sample_ticks / (TICK_HZ * self.speed))

    def add(self, f) -> None:
        if any(g.frame_id == f.frame_id for g in self.frames):
            return
        self.frames.append(f)
        self.frames.sort(key=lambda g: (g.tick, g.frame_id))
        keep = self.frames[-1].tick - (self.spec.count - 1) * self.spec.spacing_ticks - 2 * self.spec.sample_ticks
        self.frames = [g for g in self.frames if g.tick >= keep]

    def pick(self, newest) -> list:
        """The images for a call on `newest` (a frame just taken), oldest first, newest last.
        Image k back is the buffered frame closest to newest.tick - k*spacing, if one is within
        sample_ticks of it and older than image k-1; otherwise it is left out.
        Per turn: the frames of the last count-1 calls, then `newest`."""
        if self.spec.per_turn:
            self.turns = [*self.turns, newest][-self.spec.count:]
            return list(self.turns)            # taken by page.observe(), so already saved
        self.add(newest)
        sp, tol = self.spec.spacing_ticks, self.spec.sample_ticks
        out = [newest]
        for k in range(1, self.spec.count):
            target = newest.tick - k * sp
            if target < -tol:
                break                          # before the episode started
            older = [g for g in self.frames if g.tick < out[-1].tick]
            if not older:
                break
            best = min(older, key=lambda g: (abs(g.tick - target), -g.tick))
            if abs(best.tick - target) <= tol:
                out.append(best)
        save = getattr(self.page, "save_frame", None)
        for f in out:
            if save:
                save(f)
        return out[::-1]
