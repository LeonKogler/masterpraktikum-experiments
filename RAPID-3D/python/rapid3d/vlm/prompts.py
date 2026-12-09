"""Prompts of the VLM agents, built from the templates in prompts/.

The synchronous prompt is E0's single-model prompt (E0/experiments/prompts/system_single.txt)
with two changes: no limit on the number of actions (the platform has none), and a time budget
per answer instead. As in E0, each turn sends the newest image and the images of the last two
turns, oldest first, each labelled with its age; the older ones also say how long the agent
thought after them and what then ran, the newest when the next actions are expected to start.
All times are game time, taken from the ticks the platform reports.

The asynchronous prompt (prompts/system_async.txt) differs only where the modes differ: the
actions run while the model thinks, so the older images say when the answer to them came and
how long its actions ran, and the newest image says what will run until the answer arrives.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from string import Template

from .openrouter import png_part

PROMPTS = Path(__file__).with_name("prompts")
TICK_MS = 1000 / 60


def ms_of_ticks(ticks: int) -> int:
    return round(ticks * TICK_MS)


@dataclass
class Turn:
    """One finished turn: the frame the agent saw and what happened after it."""
    frame_id: int
    tick: int
    time_ms: int
    png: bytes
    think_ms: int = 0                  # from the frame until the actions started (or the next look)
    actions: list | None = None        # the list as the model sent it; None if the answer was invalid
    invalid: str | None = None         # why the answer was invalid
    ran_ms: int = 0                    # how long the actions ran
    cut: bool = False                  # the list was longer than the budget and was cut off


def system_prompt(task: dict, budget_ms: int, mode: str = "sync") -> str:
    keys = "\n".join(f"- {k}: {v}" for k, v in task["keys"].items())
    controls = Template((PROMPTS / "controls.txt").read_text()).substitute(keys=keys)
    return Template((PROMPTS / f"system_{mode}.txt").read_text()).substitute(
        task_sentence=task["sentence"], controls=controls, budget_ms=budget_ms)


def describe_turn(t: Turn, budget_ms: int) -> str:
    if t.invalid is not None:
        return f" Then you thought for {t.think_ms} ms, pressing nothing, and your answer was invalid ({t.invalid}), so nothing ran."
    cut = f" (cut off at {budget_ms} ms)" if t.cut else ""
    return f" Then you thought for {t.think_ms} ms, pressing nothing, and {json.dumps(t.actions)} ran for {t.ran_ms} ms{cut}."


def user_content(history: list[Turn], newest: Turn, memory: str | None, budget_ms: int) -> list[dict]:
    shown = [*history[-2:], newest]
    n = len(shown)
    parts: list[dict] = []
    for i, t in enumerate(shown, 1):
        age = newest.time_ms - t.time_ms
        text = f"Image {i} of {n}, {age} ms old"
        if t is newest:
            text += " (newest)."
            if history:
                last = history[-1].think_ms
                text += f" Your last answer took {last} ms, so expect your actions to start about {last} ms after this image."
        else:
            text += "." + describe_turn(t, budget_ms)
        parts.append({"type": "text", "text": text})
        parts.append(png_part(t.png))
    parts.append({"type": "text", "text": f"Your memory: {memory if memory else '(empty)'}"})
    parts.append({"type": "text", "text": "Answer now with the JSON object."})
    return parts


def text_only(messages: list[dict]) -> list[dict]:
    """The messages without image data, for the log."""
    out = []
    for m in messages:
        c = m["content"]
        if isinstance(c, list):
            c = [p if p["type"] == "text" else {"type": "image"} for p in c]
        out.append({"role": m["role"], "content": c})
    return out


# ---- asynchronous mode ------------------------------------------------------------------------
@dataclass
class AsyncTurn:
    """One turn of the asynchronous agent: the frame, and what happened after it, in ticks."""
    frame_id: int
    tick: int
    time_ms: int
    png: bytes
    answer_tick: int | None = None     # when the answer arrived
    actions: list | None = None
    invalid: str | None = None
    start_tick: int | None = None      # when its actions started
    end_tick: int | None = None        # when they ended (None while running)
    planned: int = 0                   # planned length in ticks (after the budget cut)
    cut: bool = False                  # longer than the budget
    replaced: bool = False             # cut short by the next answer


def describe_async_turn(t: AsyncTurn, newest_tick: int, budget_ms: int) -> str:
    came = ms_of_ticks((t.answer_tick or t.tick) - t.tick)
    if t.invalid is not None:
        return f" Your answer to it came {came} ms later and was invalid ({t.invalid}), so nothing changed."
    acts = json.dumps(t.actions)
    if t.end_tick is None or t.end_tick > newest_tick:
        return f" Your answer to it came {came} ms later; {acts} started then and is still running."
    if t.planned == 0:
        return f" Your answer to it came {came} ms later; {acts} then ran at once."
    ran = ms_of_ticks(t.end_tick - t.start_tick)
    how = ("replaced by your next answer" if t.replaced
           else f"cut off at {budget_ms} ms" if t.cut else "finished")
    return f" Your answer to it came {came} ms later; {acts} then ran for {ran} ms ({how})."


def user_content_async(history: list[AsyncTurn], newest: AsyncTurn, meanwhile: list, expected_ms: int,
                       memory: str | None, budget_ms: int) -> list[dict]:
    """meanwhile: the actions expected to run from the newest image until the answer arrives,
    which is expected `expected_ms` after it."""
    shown = [*history[-2:], newest]
    n = len(shown)
    parts: list[dict] = []
    for i, t in enumerate(shown, 1):
        text = f"Image {i} of {n}, {newest.time_ms - t.time_ms} ms old"
        if t is newest:
            text += (f" (newest). Your answer is expected about {expected_ms} ms after this image; "
                     f"until then these actions run: {json.dumps(meanwhile)}.")
        else:
            text += "." + describe_async_turn(t, newest.tick, budget_ms)
        parts.append({"type": "text", "text": text})
        parts.append(png_part(t.png))
    parts.append({"type": "text", "text": f"Your memory: {memory if memory else '(empty)'}"})
    parts.append({"type": "text", "text": "Answer now with the JSON object."})
    return parts
