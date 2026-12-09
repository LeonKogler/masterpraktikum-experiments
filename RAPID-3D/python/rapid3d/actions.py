"""The action format, on the harness side.

`check_actions` applies the same rules as the platform (web/src/platform/actions.ts); both are
tested against spec/action_cases.json. `parse_answer` checks a model's raw answer text, as the
E0 checker did (E0/scripts/e0_prompts.py), and adds the fast worker's answer of the dual agent.

    [["turn", -30, 0], ["w", 400], ["w+d", 200], ["wait", 300]]
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable

MAX_ACTIONS = 4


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
    if not 1 <= len(raw) <= MAX_ACTIONS:
        return f"{len(raw)} actions; 1 to {MAX_ACTIONS} are allowed"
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
