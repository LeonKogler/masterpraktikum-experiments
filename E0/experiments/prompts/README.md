# E0 prompts

Following the proposal's harness: role, controls, task sentence, output format; one template
for all models; one JSON object as the answer, no reasoning text. The runner builds every
request with `../../scripts/e0_prompts.py`.

| File | What it is | Used in E0 for |
|---|---|---|
| `controls.txt` | shared block: action format and the task's keys (`$keys`) | both |
| `system_single.txt` | single model in the sequential mode (as in E1) | fast candidates |
| `system_slow.txt` | slow worker of the dual agent (as in E3) | slow candidates |
| `examples/test_room_single.md` | filled-in example: 3 images | read what fast candidates get |
| `examples/test_room_slow.md` | filled-in example: 10 images | read what slow candidates get |

Placeholders (Python `string.Template`): `$task_sentence` and `$keys` from `task.json`,
`$controls` = `controls.txt` filled in.

## What each prompt gets and answers

| Prompt | Images in the user message | Other inputs | Answer |
|---|---|---|---|
| single | the newest image + the images of the last two turns (3) | memory | `{"actions": [...], "memory": null}` |
| slow | the images since the last slow call, up to 10 (E0: 3 and 10) | current subgoal, memory | `{"subgoal": "...", "memory": null}` |

Every image is preceded by `Image i of n, <age> ms old.` (age relative to the newest image).
In the single prompt each older image also says what happened after it, and the newest one
when the next actions are expected to start (the last thinking time):

```text
Image 1 of 3, 1750 ms old. Then you thought for 650 ms, pressing nothing, and [["turn", 13, 4], ["w", 200]] ran for 200 ms.
Image 2 of 3, 900 ms old. Then you thought for 700 ms, pressing nothing, and [["turn", -32, -5], ["w", 200]] ran for 200 ms.
Image 3 of 3, 0 ms old (newest). Your last answer took 700 ms, so expect your actions to start about 700 ms after this image.
```

In E0 the memory is always empty and the thinking times come from the scripted run, not from
the model; this does not change the number of tokens much, which is what latency depends on.

## Choices made here (check before the main runs)

- The single prompt says how the sequential turns work ("while you think you press nothing,
  but the game keeps running"); the slow prompt says "The game keeps running while you think."
- Expected thinking time = the last thinking time.
- The single prompt ends with a complete example answer, `{"actions": [["w", 400]], "memory": null}`,
  because small models otherwise drop the outer list for a single action (Qwen3.5 0.8B sent
  `{"actions": ["wait", 684]}` in the first smoke test).
- Keys are listed per task, so a task without jumping does not offer `space`.
- Turn signs: negative yaw = left (proposal); positive pitch = up.
- `memory: null` keeps the note, for the slow worker too.
