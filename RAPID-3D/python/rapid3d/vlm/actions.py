"""E0-style action lists, on the agent side.

The platform itself only knows `page.act(keys, yaw, pitch)`. Agents that plan in action lists,
as in E0, use the helpers here:

    [["turn", -30, 0], ["w", 400], ["w+d", 200], ["wait", 300]]

- `check_actions` checks a list (the E0 checker's rules, without a length limit);
- `parse_answer` checks a model's raw answer text and adds the fast worker's answer of the
  dual agent;
- `run_actions` plays a list through `page.act`, timed by the wall clock.
"""

from __future__ import annotations

import asyncio
import json
import math
from collections.abc import Iterable, Sequence
from typing import Any

TICK_HZ = 60


def _num(v: object) -> bool:
    # bool is an int in Python; JSON true must not count as a duration or an angle
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _show(v: object) -> str:
    return json.dumps(v)


def check_actions(raw: object, keys: Iterable[str]) -> str | None:
    """Return None if `raw` is a valid action list for a task with these keys, else the reason."""
    allowed = set(keys)
    if not isinstance(raw, list):
        return 'no action list: "actions" is missing or not a list'
    if raw and isinstance(raw[0], str):
        return f"single action without the outer list: got {_show(raw)}, expected [{_show(raw)}]"
    if not raw:
        return "empty action list; at least one action is needed"
    for a in raw:
        if not (isinstance(a, list) and len(a) >= 2):
            return f'action is not a list like ["w", 400]: {_show(a)}'
        if a[0] == "turn":
            if len(a) != 3 or not all(_num(v) for v in a[1:]):
                return f'turn needs yaw and pitch in degrees, like ["turn", -30, 0]: {_show(a)}'
            continue
        if len(a) != 2 or not _num(a[1]) or a[1] <= 0:
            return f"key press or wait needs one positive duration in ms: {_show(a)}"
        if a[0] == "wait":
            continue
        if not (isinstance(a[0], str) and set(a[0].split("+")) <= allowed):
            return f"unknown key (allowed: {', '.join(sorted(allowed))}): {_show(a)}"
    return None


def parse_answer(kind: str, text: str, keys: Iterable[str]) -> tuple[dict | None, str | None, dict]:
    """Check a model's answer text. Returns (parsed object, reason it is invalid or None, notes).

    kind: "single" -> {"actions": [...], "memory": null | text}
          "fast"   -> {"actions": [...], "help": true | false}   (fast worker of the dual agent)
          "slow"   -> {"subgoal": text, "memory": null | text}
    A ```json fence or a <think> block around the object is tolerated but noted, because a
    harness can strip them; any other text around the object makes the answer invalid.
    """
    notes: dict = {}
    s = text.strip()
    if "<think>" in s and "</think>" in s:
        notes["think_chars"] = s.index("</think>") - s.index("<think>")
        s = s.split("</think>", 1)[1].strip()
    if s.startswith("```"):
        notes["fenced"] = True
        s = s.strip("`").removeprefix("json").strip()
    try:
        obj = json.loads(s)
    except json.JSONDecodeError as e:
        i, j = s.find("{"), s.rfind("}")
        if i == -1:
            return None, "no JSON object, only text", notes
        if i < j and (i > 0 or j < len(s) - 1):
            try:
                json.loads(s[i:j + 1])
                return None, (f"text around the JSON object ({i} chars before, {len(s) - j - 1} after); "
                              "only the object is allowed"), notes
            except json.JSONDecodeError:
                pass
        return None, f"broken JSON ({e.msg} at char {e.pos})", notes
    if not isinstance(obj, dict):
        return None, "not a JSON object", notes
    if kind in ("single", "fast"):
        err = check_actions(obj.get("actions"), keys)
        if err:
            return obj, err, notes
        if kind == "single" and obj.get("memory") is not None and not isinstance(obj["memory"], str):
            return obj, "memory not null or text", notes
        if kind == "fast" and not isinstance(obj.get("help", False), bool):
            return obj, '"help" must be true or false', notes
    elif kind == "slow":
        if not isinstance(obj.get("subgoal"), str) or not obj["subgoal"].strip():
            return obj, '"subgoal" is missing or empty', notes
        if obj.get("memory") is not None and not isinstance(obj["memory"], str):
            return obj, "memory not null or text", notes
    else:
        raise ValueError(f"unknown answer kind {kind!r}")
    return obj, None, notes


def planned_ticks(actions: Sequence[Sequence[Any]], max_ms: float | None = None) -> tuple[int, bool]:
    """How many ticks run_actions will play this list for, and whether it will cut it."""
    budget = None if max_ms is None else max(1, round(max_ms / 1000 * TICK_HZ))
    total = sum(max(1, round(a[1] / 1000 * TICK_HZ)) for a in actions if a[0] != "turn")
    if budget is not None and total > budget:
        return budget, True
    return total, False


async def run_actions(page: Any, actions: Sequence[Sequence[Any]], speed: float = 1,
                      max_ms: float | None = None, started: asyncio.Future | None = None) -> dict:
    """Play a valid action list through `page.act` (any object with that method).

    - Turns at the head of the list are sent together with the key press that follows them.
    - ["keys", ms] and ["wait", ms] last round(ms / 1000 * 60) ticks (at least one) of game
      time; at world speed `speed` that is that many ticks / (60 * speed) seconds.
    - max_ms: time budget of the list in game ms. A press that would go beyond it is
      shortened, everything after it is dropped (turns too), and the list is "cut".
    - After the list nothing is held. The call returns only once that last act (the release,
      with any turn at the end of the list) has taken effect, so a frame taken right after it
      shows the result of the whole list.
    - started: a future that is set to the start tick as soon as the first act has been sent
      (for callers that run the list as a task and need to know when it began).
    Returns {"start_tick", "end_tick", "ticks", "cut"}: the tick at which the first act and the
    final release applied, the planned length in ticks, and whether the list was cut.
    The timing comes from this process's clock, so a press can start or end up to about one
    tick (17 ms) later than planned; the platform logs the tick at which each act applied.
    To replace a running list (e.g. when a new model answer arrives), cancel the task that runs
    it and start the new one: the new list's first act overrides the held keys.
    """
    try:
        r = await play_actions(page, actions, speed, max_ms, started)
        end_tick = await page.act([], r["yaw"], r["pitch"])
        if started is not None and not started.done():   # a list of turns only
            started.set_result(end_tick)
    except BaseException as e:
        if started is not None and not started.done():
            if isinstance(e, Exception):
                started.set_exception(e)
            else:
                started.cancel()
        raise
    # The act applies at the next tick, at most one tick from now: wait for it, so the next
    # frame does not show the view from before a final turn.
    await asyncio.sleep(1 / (TICK_HZ * speed) + 0.002)
    return {"start_tick": end_tick if r["start_tick"] is None else r["start_tick"], "end_tick": end_tick,
            "ticks": r["ticks"], "cut": r["cut"]}


async def play_actions(page: Any, actions: Sequence[Sequence[Any]], speed: float = 1, max_ms: float | None = None,
                       started: asyncio.Future | None = None) -> dict:
    """The key presses and waits of a list, without the final release (run_actions' first part).
    Returns {"start_tick" (None if nothing was sent), "ticks", "cut", "yaw", "pitch"}: the last
    two are turns at the end of the list that are still to be sent with the release."""
    loop = asyncio.get_running_loop()
    due = loop.time()
    budget = None if max_ms is None else max(1, round(max_ms / 1000 * TICK_HZ))
    used = 0
    cut = False
    start_tick = None
    yaw = pitch = 0.0
    for a in actions:
        if a[0] == "turn":
            yaw += a[1]
            pitch += a[2]
            continue
        ticks = max(1, round(a[1] / 1000 * TICK_HZ))
        if budget is not None and used + ticks > budget:
            cut, ticks = True, budget - used
            if ticks <= 0:
                break
        keys = [] if a[0] == "wait" else a[0].split("+")
        t = await page.act(keys, yaw, pitch)
        if start_tick is None:
            start_tick = t
            if started is not None and not started.done():
                started.set_result(t)
        yaw = pitch = 0.0
        used += ticks
        due += ticks / (TICK_HZ * speed)
        await asyncio.sleep(max(0.0, due - loop.time()))
        if cut:
            break
    if cut:
        yaw = pitch = 0.0                     # turns beyond the budget do not run
    return {"start_tick": start_tick, "ticks": used, "cut": cut, "yaw": yaw, "pitch": pitch}


def actions_between(actions: Sequence[Sequence[Any]], from_tick: int, to_tick: int,
                    max_ms: float | None = None) -> list[list]:
    """What a list played by run_actions does between `from_tick` and `to_tick` (counted from
    its start), as an action list in ms: the part of each press or wait inside the window,
    the turns that apply after `from_tick` and before `to_tick`, and ["wait", ms] for any time
    after the list has ended (nothing is pressed then). Durations are rounded to whole ticks."""
    budget = None if max_ms is None else max(1, round(max_ms / 1000 * TICK_HZ))
    out: list[list] = []

    def add(kind: str, ticks: int) -> None:
        ms = round(ticks * 1000 / TICK_HZ)
        if out and out[-1][0] == kind:
            out[-1][1] += ms
        else:
            out.append([kind, ms])

    played: list[tuple[int, list]] = []       # (tick from the start, action), as run_actions plays it
    pending: list[list] = []                   # turns waiting for the next act
    pos = 0
    for a in actions:
        if a[0] == "turn":
            pending.append(a)
            continue
        ticks = max(1, round(a[1] / 1000 * TICK_HZ))
        cut = budget is not None and pos + ticks > budget
        if cut:
            ticks = budget - pos
            if ticks <= 0:
                pending = []                   # turns beyond the budget do not run
                break
        played += [(pos, t) for t in pending] + [(pos, [a[0], ticks])]
        pending = []
        pos += ticks
        if cut:
            break
    played += [(pos, t) for t in pending]      # sent with the release
    for at, a in played:
        if a[0] == "turn":
            if from_tick < at < to_tick:       # at or before from_tick it has already applied
                out.append(["turn", a[1], a[2]])
            continue
        lo, hi = max(at, from_tick), min(at + a[1], to_tick)
        if hi > lo:
            add(a[0], hi - lo)
    if to_tick > max(pos, from_tick):
        add("wait", to_tick - max(pos, from_tick))
    return out
