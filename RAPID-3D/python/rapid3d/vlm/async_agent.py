"""The asynchronous VLM agent: the model thinks while the actions run.

Same model, images, prompt layout, history and action budget as the synchronous agent
(sync_agent.py); only the timing differs:

- The model is called without a break: as soon as an answer has arrived (and its actions have
  started), the agent takes the next frame and calls the model again.
- A valid answer's action list (a "chunk", at most `budget_ms` of game time) starts at once
  and replaces the running chunk: that one is cut short where the new one starts (the new
  first act replaces the held keys, so nothing is released in between). An invalid answer
  changes nothing; the running chunk goes on.
- When a chunk has ended before the next answer arrives, nothing is pressed until it does.
- With each frame the model is told what will still run while it thinks: the part of the
  running chunk from the frame on, for as long as an answer is expected to take (the median of
  the last 5 answers, from frame to answer, or the model's E0 p90 before the first one).

Logged per call (page.log): type "model_call" as in the synchronous agent, plus the expected
answer time and the actions expected to run meanwhile; per chunk: type "chunk" with the call,
start tick and planned length (the episode view ends a chunk where the next one starts).
"""

from __future__ import annotations

import asyncio
import statistics
from collections import deque
from collections.abc import Callable

from .actions import actions_between, parse_answer, planned_ticks, run_actions
from .frames import FrameBuffer, FrameSpec
from .models import ModelSpec
from .openrouter import OpenRouter
from .prompts import AsyncTurn, ms_of_ticks, system_prompt, text_only, user_content_async

PROMPT_VERSION = "async-frames-1"
TICK_HZ = 60
RECENT = 5                 # expected answer time = median of the last RECENT answers


def make_async_agent(spec: ModelSpec, frames: FrameSpec, budget_ms: int | None = None,
                     client: Callable[[ModelSpec], object] | None = None, first_latency_s: float | None = None):
    """An agent `play(page, info)` that calls `spec` asynchronously with these images per call
    and this action budget per chunk (default: the model's E0 p90 rounded up to whole seconds,
    as in the synchronous agent). `first_latency_s`: expected answer time before the first
    answer (default E0 p90)."""
    budget = budget_ms or spec.budget_ms
    make_client = client or OpenRouter
    first = spec.e0_p90_s if first_latency_s is None else first_latency_s

    async def play(page, info: dict) -> None:
        task, speed = info["task"], info["speed"]
        keys = list(task["keys"])
        system = system_prompt(task, budget, frames, mode="async")
        await page.log({"type": "agent_config", "mode": "async", "prompt_version": PROMPT_VERSION,
                        "frames": frames.public(),
                        "model": spec.name, "model_id": spec.model, "provider": spec.provider,
                        "reasoning": spec.reasoning, "max_tokens": spec.max_tokens, "temperature": spec.temperature,
                        "budget_ms": budget, "e0_p90_s": spec.e0_p90_s, "e0_setting": spec.e0_setting,
                        "first_latency_s": first, "recent": RECENT, "system_prompt": system})
        loop = asyncio.get_running_loop()
        answer_ticks: deque[int] = deque(maxlen=RECENT)   # frame -> answer, in ticks
        history: list[AsyncTurn] = []
        memory: str | None = None
        running: tuple[AsyncTurn, asyncio.Task] | None = None   # the last chunk and the task playing it
        after = 0                                         # no frame from before this tick
        n_call = 0

        async def play_chunk(turn: AsyncTurn, started: asyncio.Future) -> None:
            r = await run_actions(page, turn.actions, speed=speed, max_ms=budget, started=started)
            turn.end_tick = r["end_tick"]

        try:
            async with make_client(spec) as model, FrameBuffer(page, frames, speed) as buffer:
                while True:
                    f = await page.observe()
                    while f.tick < after:
                        await asyncio.sleep(1 / (TICK_HZ * speed))
                        f = await page.observe()
                    if running is not None and running[1].done() and not running[1].cancelled() \
                            and running[1].exception() is not None:
                        raise running[1].exception()      # e.g. the page refused an act
                    turn = AsyncTurn(f.frame_id, f.tick, f.time_ms)
                    images = buffer.pick(f)
                    expected = round(statistics.median(answer_ticks)) if answer_ticks else round(first * TICK_HZ)
                    if running is not None:
                        last = running[0]
                        since = f.tick - last.start_tick
                        meanwhile = actions_between(last.actions, since, since + expected, budget)
                    else:
                        meanwhile = actions_between([], 0, expected)
                    messages = [{"role": "system", "content": system},
                                {"role": "user", "content": user_content_async(history, turn, images, meanwhile,
                                                                               ms_of_ticks(expected), memory, budget)}]
                    res = await model.complete(messages)
                    if res["ok"]:
                        obj, reason, notes = parse_answer("single", res["answer"], keys)
                    else:
                        obj, reason, notes = None, f"call failed: {res['error']}", {}
                    n_call += 1
                    turn.answer_tick = await page.log({
                        "type": "model_call", "call": n_call, "model": spec.name, "frame_id": f.frame_id,
                        "frame_tick": f.tick,
                        "images": [x.frame_id for x in images],
                        "expected_answer_ms": ms_of_ticks(expected), "expected_meanwhile": meanwhile,
                        "valid": reason is None, "invalid_reason": reason, "answer_notes": notes,
                        **{k: v for k, v in res.items() if k != "ok"},
                        "prompt": text_only(messages)[1]["content"]})
                    answer_ticks.append(turn.answer_tick - f.tick)
                    if reason is None:
                        if isinstance(obj.get("memory"), str):
                            memory = obj["memory"]
                        turn.actions = obj["actions"]
                        turn.planned, turn.cut = planned_ticks(turn.actions, budget)
                        if running is not None:
                            running[1].cancel()           # cut short: the new chunk replaces it
                            await asyncio.gather(running[1], return_exceptions=True)
                        started = loop.create_future()
                        chunk = asyncio.create_task(play_chunk(turn, started))
                        turn.start_tick = await started
                        if running is not None and running[0].end_tick is None:
                            last = running[0]
                            planned_end = last.start_tick + last.planned
                            last.end_tick = min(turn.start_tick, planned_end)
                            last.replaced = turn.start_tick < planned_end
                        running = (turn, chunk)
                        after = turn.start_tick
                        await page.log({"type": "chunk", "call": n_call, "frame_id": f.frame_id,
                                        "start_tick": turn.start_tick, "planned_ticks": turn.planned, "cut": turn.cut,
                                        "actions": turn.actions})
                    else:
                        turn.invalid = reason
                    history = [*history[-1:], turn]
        finally:
            if running is not None:
                running[1].cancel()
                await asyncio.gather(running[1], return_exceptions=True)

    return play
