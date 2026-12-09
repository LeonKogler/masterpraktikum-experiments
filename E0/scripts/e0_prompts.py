"""Build the E0 prompts from the templates in experiments/prompts and the recorded frames.

Two kinds of prompt:
  "single": the single-model prompt of E1 (sequential mode). 3 images: the newest and those
            of the last two turns, each older one with what happened after it (thinking time,
            actions, how long they ran); the newest with the expected start of the next
            actions (= the last thinking time).
  "slow":   the slow-worker prompt of E3. The images since the last slow call (up to 10),
            each with its age.

A request is returned as chat messages in the OpenAI format (what OpenRouter accepts). Image
parts carry the frame's file path; the runner turns them into base64 for the API, or passes
the paths to mlx-vlm for local models.
"""

from __future__ import annotations

import json
from pathlib import Path
from string import Template

EXP = Path(__file__).resolve().parents[1] / "experiments"
PROMPTS = EXP / "prompts"
TASK_DIR = EXP / "tasks" / "test_room"
FRAMES_DIR = EXP / "frames" / "test_room"


def load_task() -> dict:
    return json.loads((TASK_DIR / "task.json").read_text())


def load_frames() -> list[dict]:
    return json.loads((FRAMES_DIR / "frames.json").read_text())["frames"]


def window(frames: list[dict], start: int, n_images: int) -> list[dict]:
    """n consecutive frames from `start`, with ages relative to the newest of them."""
    chosen = frames[start:start + n_images]
    if len(chosen) < n_images:
        raise ValueError(f"not enough frames for a window of {n_images} at {start}")
    newest = chosen[-1]["time_ms"]
    return [{**f, "age_ms": newest - f["time_ms"]} for f in chosen]


def system_prompt(kind: str, task: dict) -> str:
    keys = "\n".join(f"- {k}: {v}" for k, v in task["keys"].items())
    controls = Template((PROMPTS / "controls.txt").read_text()).substitute(keys=keys)
    tpl = Template((PROMPTS / f"system_{kind}.txt").read_text())
    return tpl.substitute(task_sentence=task["task_sentence"], controls=controls)


def user_content(kind: str, frames: list[dict]) -> list[dict]:
    n = len(frames)
    parts: list[dict] = []
    if kind == "slow":
        parts.append({"type": "text", "text": f"Images since your last call ({n}, oldest first):"})
    for i, f in enumerate(frames, 1):
        newest = i == n
        text = f"Image {i} of {n}, {f['age_ms']} ms old" + (" (newest)." if newest else ".")
        if kind == "single":
            if not newest:
                text += (f" Then you thought for {f['think_ms_after']} ms, pressing nothing, and "
                         f"{json.dumps(f['actions_after'])} ran for {f['actions_ms_after']} ms.")
            elif n > 1:
                last = frames[-2]["think_ms_after"]
                text += (f" Your last answer took {last} ms, so expect your actions to start "
                         f"about {last} ms after this image.")
        parts.append({"type": "text", "text": text})
        parts.append({"type": "image_url", "image_url": {"url": str(FRAMES_DIR / f["file"])}})
    if kind == "single":
        parts.append({"type": "text", "text": "Your memory: (empty)"})
    else:
        parts.append({"type": "text", "text": "Current subgoal: (none yet)\nYour memory: (empty)"})
    parts.append({"type": "text", "text": "Answer now with the JSON object."})
    return parts


def build_messages(kind: str, task: dict, frames: list[dict]) -> list[dict]:
    return [{"role": "system", "content": system_prompt(kind, task)},
            {"role": "user", "content": user_content(kind, frames)}]


def image_paths(messages: list[dict]) -> list[str]:
    return [p["image_url"]["url"] for m in messages if isinstance(m["content"], list)
            for p in m["content"] if p["type"] == "image_url"]


# ---- checking an answer ---------------------------------------------------------------
def parse_answer(kind: str, text: str, keys: set[str]) -> tuple[dict | None, str | None, dict]:
    """Return (parsed object, reason it is invalid or None, notes). An answer is valid if it
    is one JSON object of the expected shape; a ```json fence or a <think> block around it is
    tolerated but noted, because a harness can strip them."""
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
    if kind == "single":
        acts = obj.get("actions")
        if not isinstance(acts, list):
            return obj, "no action list: \"actions\" is missing or not a list", notes
        if acts and isinstance(acts[0], str):
            return obj, (f"single action without the outer list: got {json.dumps(acts)}, "
                         f"expected [{json.dumps(acts)}]"), notes
        if not 1 <= len(acts) <= 4:
            return obj, f"{len(acts)} actions; 1 to 4 are allowed", notes
        for a in acts:
            if not (isinstance(a, list) and len(a) >= 2):
                return obj, f"action is not a list like [\"w\", 400]: {json.dumps(a)}", notes
            if a[0] == "turn":
                if len(a) != 3 or not all(isinstance(v, (int, float)) for v in a[1:]):
                    return obj, f"turn needs yaw and pitch in degrees, like [\"turn\", -30, 0]: {json.dumps(a)}", notes
            elif len(a) != 2 or not isinstance(a[1], (int, float)) or a[1] <= 0:
                return obj, f"key press or wait needs one positive duration in ms: {json.dumps(a)}", notes
            elif a[0] != "wait" and not (isinstance(a[0], str) and set(a[0].split("+")) <= keys):
                return obj, f"unknown key (allowed: {', '.join(sorted(keys))}): {json.dumps(a)}", notes
        if "memory" in obj and obj["memory"] is not None and not isinstance(obj["memory"], str):
            return obj, "memory not null or text", notes
    else:
        if not isinstance(obj.get("subgoal"), str) or not obj["subgoal"].strip():
            return obj, "\"subgoal\" is missing or empty", notes
        if "memory" in obj and obj["memory"] is not None and not isinstance(obj["memory"], str):
            return obj, "memory not null or text", notes
    return obj, None, notes
