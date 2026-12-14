"""The synchronous VLM agent (sequential mode): look, think, act, look again.

Each turn:
1. take a frame (page.observe);
2. send it with up to frames.count - 1 earlier frames, spaced frames.spacing_s apart
   (frames.py), and the last two turns to the model and wait for the answer; meanwhile nothing
   is pressed, but the world keeps running;
3. run the answer's action list for at most `budget_ms` of game time (longer lists are cut);
   then all keys are released and the next turn starts at once.
An invalid answer or a failed call runs nothing; the next turn starts at once and its prompt
says why the last answer was invalid.

Every call is logged (page.log, type "model_call") with latency, tokens, cost, the raw answer
and the prompt text (without images), so the episode log alone gives idle time and cost.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from .actions import parse_answer, run_actions
from .frames import FrameBuffer, FrameSpec
from .models import ModelSpec
from .openrouter import OpenRouter
from .prompts import Turn, ms_of_ticks, system_prompt, text_only, user_content

PROMPT_VERSION = "sync-frames-1"

Complete = Callable[[list[dict]], Awaitable[dict]]


def make_sync_agent(spec: ModelSpec, frames: FrameSpec, budget_ms: int | None = None,
                    client: Callable[[ModelSpec], object] | None = None):
    """An agent `play(page, info)` that calls `spec` synchronously with these images per call
    and this action budget (default: the model's E0 p90 rounded up to whole seconds). `client`
    builds the model client (an async context manager with `complete(messages)`); OpenRouter by
    default."""
    budget = budget_ms or spec.budget_ms
    make_client = client or OpenRouter

    async def play(page, info: dict) -> None:
        task, speed = info["task"], info["speed"]
        keys = list(task["keys"])
        system = system_prompt(task, budget, frames)
        await page.log({"type": "agent_config", "mode": "sync", "prompt_version": PROMPT_VERSION,
                        "frames": frames.public(),
                        "model": spec.name, "model_id": spec.model, "provider": spec.provider,
                        "reasoning": spec.reasoning, "max_tokens": spec.max_tokens, "temperature": spec.temperature,
                        "budget_ms": budget, "e0_p90_s": spec.e0_p90_s, "e0_setting": spec.e0_setting,
                        "system_prompt": system})
        history: list[Turn] = []
        memory: str | None = None
        after = 0                                  # the tick at which the last turn's actions took effect
        async with make_client(spec) as model, FrameBuffer(page, frames, speed) as buffer:
            while True:
                f = await page.observe()
                while f.tick < after:              # never show a frame from before the last act
                    await asyncio.sleep(1 / (60 * speed))
                    f = await page.observe()
                turn = Turn(f.frame_id, f.tick, f.time_ms)
                images = buffer.pick(f)
                messages = [{"role": "system", "content": system},
                            {"role": "user", "content": user_content(history, turn, images, memory, budget)}]
                res = await model.complete(messages)
                if res["ok"]:
                    obj, reason, notes = parse_answer("single", res["answer"], keys)
                else:
                    obj, reason, notes = None, f"call failed: {res['error']}", {}
                await page.log({"type": "model_call", "model": spec.name, "frame_id": f.frame_id,
                                "frame_tick": f.tick,
                                "images": [x.frame_id for x in images],
                                "valid": reason is None, "invalid_reason": reason, "answer_notes": notes,
                                **{k: v for k, v in res.items() if k != "ok"},
                                "prompt": text_only(messages)[1]["content"]})
                if reason is None:
                    if isinstance(obj.get("memory"), str):
                        memory = obj["memory"]
                    r = await run_actions(page, obj["actions"], speed=speed, max_ms=budget)
                    turn.actions, turn.cut = obj["actions"], r["cut"]
                    turn.think_ms = ms_of_ticks(r["start_tick"] - f.tick)
                    turn.ran_ms = ms_of_ticks(r["end_tick"] - r["start_tick"])
                    after = r["end_tick"]
                else:
                    now = await page.act([])
                    turn.invalid = reason
                    turn.think_ms = ms_of_ticks(now - f.tick)
                    after = now
                history = [*history[-1:], turn]

    return play
