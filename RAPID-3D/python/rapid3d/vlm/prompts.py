"""Prompts of the VLM agents, built from the templates in prompts/.

The synchronous prompt is E0's single-model prompt (E0/experiments/prompts/system_single.txt)
with two changes: no limit on the number of actions (the platform has none), and a time budget
per answer instead. The asynchronous prompt (prompts/system_async.txt) differs only where the
modes differ: the actions run while the model thinks.

Each call sends up to `count` images (frames.py: spaced in time, or one per turn), oldest
first, each labelled with its age; the newest also says when the next actions are expected to start (sync) or what
will run until the answer arrives (async). A separate list says what happened in the last two
turns. All times are game time, taken from the ticks the platform reports.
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
    """One finished turn of the synchronous agent: when it looked and what happened after."""
    frame_id: int
    tick: int
    time_ms: int
    think_ms: int = 0                  # from the frame until the actions started (or the next look)
    actions: list | None = None        # the list as the model sent it; None if the answer was invalid
    invalid: str | None = None         # why the answer was invalid
    ran_ms: int = 0                    # how long the actions ran
    cut: bool = False                  # the list was longer than the budget and was cut off


@dataclass
class AsyncTurn:
    """One turn of the asynchronous agent: when it looked and what happened after, in ticks."""
    frame_id: int
    tick: int
    time_ms: int
    answer_tick: int | None = None     # when the answer arrived
    actions: list | None = None
    invalid: str | None = None
    start_tick: int | None = None      # when its actions started
    end_tick: int | None = None        # when they ended (None while running)
    planned: int = 0                   # planned length in ticks (after the budget cut)
    cut: bool = False                  # longer than the budget
    replaced: bool = False             # cut short by the next answer


TURN_LIST = {
    "sync": "how long you thought after each look and which actions then ran",
    "async": "when your answer to each look came and how long its actions ran",
}


def images_paragraph(mode: str, frames) -> str:
    """How the images of a turn are given (frames: a FrameSpec)."""
    if frames.count == 1:
        imgs = "Each turn you get the newest image."
    elif frames.per_turn:
        imgs = (f"Each turn you get the newest image and the images taken at the start of your last {frames.count - 1} "
                "turns, oldest first. Every image is labelled with its age in milliseconds; 0 is the newest.")
    else:
        imgs = (f"Each turn you get up to {frames.count} images taken about {frames.spacing_ms} ms apart, "
                "oldest first; the last one is the newest. Every image is labelled with its age in "
                "milliseconds; 0 is the newest.")
    return (f"{imgs} You are also told what happened in your last two turns: {TURN_LIST[mode]}. "
            "You also get your memory: a short note you wrote yourself, empty at the start.")


def system_prompt(task: dict, budget_ms: int, frames, mode: str = "sync") -> str:
    keys = "\n".join(f"- {k}: {v}" for k, v in task["keys"].items())
    controls = Template((PROMPTS / "controls.txt").read_text()).substitute(keys=keys)
    return Template((PROMPTS / f"system_{mode}.txt").read_text()).substitute(
        task_sentence=task["sentence"], controls=controls, budget_ms=budget_ms,
        images=images_paragraph(mode, frames))


def image_parts(images: list, newest_text: str) -> list[dict]:
    """The images, oldest first, each with its age; the newest also gets newest_text."""
    parts: list[dict] = []
    newest = images[-1]
    for i, f in enumerate(images, 1):
        text = f"Image {i} of {len(images)}, {newest.time_ms - f.time_ms} ms old"
        text += f" (newest).{newest_text}" if f is newest else "."
        parts.append({"type": "text", "text": text})
        parts.append(png_part(f.png))
    return parts


def turn_list(history: list, newest_time_ms: int, describe) -> dict:
    """The last two turns, as one text part."""
    if not history:
        return {"type": "text", "text": "Your last turns: none yet."}
    lines = [f"- {newest_time_ms - t.time_ms} ms ago you looked.{describe(t)}" for t in history[-2:]]
    return {"type": "text", "text": "Your last turns (oldest first):\n" + "\n".join(lines)}


def closing(memory: str | None) -> list[dict]:
    return [{"type": "text", "text": f"Your memory: {memory if memory else '(empty)'}"},
            {"type": "text", "text": "Answer now with the JSON object."}]


def describe_turn(t: Turn, budget_ms: int) -> str:
    if t.invalid is not None:
        return f" Then you thought for {t.think_ms} ms, pressing nothing, and your answer was invalid ({t.invalid}), so nothing ran."
    cut = f" (cut off at {budget_ms} ms)" if t.cut else ""
    return f" Then you thought for {t.think_ms} ms, pressing nothing, and {json.dumps(t.actions)} ran for {t.ran_ms} ms{cut}."


def user_content(history: list[Turn], newest: Turn, images: list, memory: str | None, budget_ms: int) -> list[dict]:
    """images: oldest first, the newest (the frame of `newest`) last."""
    note = ""
    if history:
        last = history[-1].think_ms
        note = f" Your last answer took {last} ms, so expect your actions to start about {last} ms after this image."
    return [*image_parts(images, note),
            turn_list(history, newest.time_ms, lambda t: describe_turn(t, budget_ms)),
            *closing(memory)]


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


def user_content_async(history: list[AsyncTurn], newest: AsyncTurn, images: list, meanwhile: list,
                       expected_ms: int, memory: str | None, budget_ms: int) -> list[dict]:
    """meanwhile: the actions expected to run from the newest image until the answer arrives,
    which is expected `expected_ms` after it. images: as in user_content."""
    note = (f" Your answer is expected about {expected_ms} ms after this image; "
            f"until then these actions run: {json.dumps(meanwhile)}.")
    return [*image_parts(images, note),
            turn_list(history, newest.time_ms, lambda t: describe_async_turn(t, newest.tick, budget_ms)),
            *closing(memory)]


def text_only(messages: list[dict]) -> list[dict]:
    """The messages without image data, for the log."""
    out = []
    for m in messages:
        c = m["content"]
        if isinstance(c, list):
            c = [p if p["type"] == "text" else {"type": "image"} for p in c]
        out.append({"role": m["role"], "content": c})
    return out
