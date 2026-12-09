"""E0 measurement: call every candidate on the recorded test-room frames and log each call.

What one call is (see config.toml):
  fast candidates: single-model prompt with 3 images (as in E1), reasoning off;
  slow candidates: slow-worker prompt with 3 and with 10 images (as in E3).
  --as-role slow calls the selected candidates as slow worker instead (e.g. fast models at 10 images).
Measured call k uses frames k, k+1, ..., so every call sees new images, as in a real run.

Latency = from sending the request until the full answer is there (the decision latency:
actions can only run once the whole JSON has arrived). Every answer is checked for a valid
action list (fast) or subgoal (slow).

Order: API candidates are interleaved call by call, so changes in provider load hit all of
them alike. Local candidates run one after another (one model at a time fits in 16 GB),
while the test scene renders in a browser to load the GPU like the simulation will
(open experiments/scene/test_room.html?load=1 first and pass --render-load).

Output: runs/<run id>/calls.jsonl (one line per call) and runs/<run id>/meta.json.

Run from E0/:
    uv run python scripts/run_e0.py --dry-run                     # build all requests, call nothing
    uv run python scripts/run_e0.py --backend openrouter          # all API candidates
    uv run python scripts/run_e0.py --backend mlx --render-load   # all local candidates
    uv run python scripts/run_e0.py --only "Qwen3.5 0.8B" --calls 1 --warmup 0   # smoke test
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import gc
import hashlib
import json
import os
import platform
import random
import subprocess
import sys
import time
import tomllib
from importlib.metadata import version
from pathlib import Path

from e0_prompts import FRAMES_DIR, PROMPTS, build_messages, image_paths, load_frames, load_task, parse_answer, window

E0 = Path(__file__).resolve().parents[1]
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


# ---- what to call -------------------------------------------------------------------
def settings_of(config: dict, candidates: list[dict], as_role: str | None = None,
                images: list[int] | None = None) -> list[dict]:
    """One setting = one candidate called with one prompt kind and number of images. By default a
    candidate is called as its own role; as_role calls it with another role's prompt (e.g. a fast
    model as slow worker), and images restricts the numbers of images."""
    out = []
    for c in candidates:
        role = config["roles"][as_role or c["role"]]
        for n in images or role["images"]:
            out.append({"candidate": c, "kind": role["prompt"], "images": n, "max_tokens": role["max_tokens"]})
    return out


def frame_start(call: int, warmup: int, n_images: int, n_frames: int) -> int:
    """Measured call k uses the window starting at frame k; warm-up calls use the last
    window, which no measured call uses (as long as there are enough frames)."""
    last = n_frames - n_images
    if call < warmup:
        return last
    return (call - warmup) % last


# ---- image size ----------------------------------------------------------------------
def scaled(messages: list[dict], scale: float) -> list[dict]:
    """Replace each frame by a copy scaled by `scale` (cached in frames/test_room_scale_<s>/)."""
    if scale == 1.0:
        return messages
    from PIL import Image

    out_dir = FRAMES_DIR.parent / f"{FRAMES_DIR.name}_scale_{scale:g}"
    out_dir.mkdir(exist_ok=True)
    new = []
    for m in messages:
        if isinstance(m["content"], list):
            parts = []
            for p in m["content"]:
                if p["type"] == "image_url":
                    src = Path(p["image_url"]["url"])
                    dst = out_dir / src.name
                    if not dst.exists():
                        im = Image.open(src)
                        im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS).save(dst)
                    p = {"type": "image_url", "image_url": {"url": str(dst)}}
                parts.append(p)
            m = {**m, "content": parts}
        new.append(m)
    return new


# ---- OpenRouter ----------------------------------------------------------------------
_b64: dict[str, str] = {}


def to_api_messages(messages: list[dict]) -> list[dict]:
    """Replace image file paths by base64 data URLs."""
    out = []
    for m in messages:
        if isinstance(m["content"], list):
            parts = []
            for p in m["content"]:
                if p["type"] == "image_url":
                    path = p["image_url"]["url"]
                    if path not in _b64:
                        _b64[path] = "data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode()
                    p = {"type": "image_url", "image_url": {"url": _b64[path]}}
                parts.append(p)
            m = {**m, "content": parts}
        out.append(m)
    return out


def call_openrouter(client, key: str, s: dict, messages: list[dict], run: dict) -> dict:
    c = s["candidate"]
    body = {
        "model": c["model"],
        "messages": to_api_messages(messages),
        "temperature": run["temperature"],
        "max_tokens": s["max_tokens"],
        "reasoning": {"effort": c["reasoning"]},
        "provider": {"only": [c["provider"]], "allow_fallbacks": False},
        "usage": {"include": True},
    }
    headers = {"Authorization": f"Bearer {key}", "X-Title": "E0 latency measurement"}
    t0 = time.perf_counter()
    try:
        r = client.post(OPENROUTER_URL, json=body, headers=headers, timeout=run["timeout_s"])
        latency = time.perf_counter() - t0
        data = r.json()
    except Exception as e:  # noqa: BLE001 - every failure is logged, the run goes on
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "latency_s": time.perf_counter() - t0}
    if r.status_code != 200 or "error" in data or not data.get("choices"):
        err = data.get("error", data) if isinstance(data, dict) else data
        return {"ok": False, "error": f"HTTP {r.status_code}: {json.dumps(err)[:500]}", "latency_s": latency}
    msg = data["choices"][0].get("message") or {}
    usage = data.get("usage") or {}
    return {
        "ok": True, "latency_s": latency, "answer": msg.get("content") or "",
        "finish_reason": data["choices"][0].get("finish_reason"),
        "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
        "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        "cost_usd": usage.get("cost"), "provider_used": data.get("provider"), "generation_id": data.get("id"),
    }


# ---- local models (MLX) --------------------------------------------------------------
def call_mlx(model, processor, s: dict, messages: list[dict], run: dict) -> dict:
    from mlx_vlm import generate
    from mlx_vlm.prompt_utils import apply_chat_template

    c = s["candidate"]
    kw = {"enable_thinking": False} if c["reasoning"] == "off" else {}
    paths = image_paths(messages)
    t0 = time.perf_counter()
    try:
        prompt = apply_chat_template(processor, model.config, messages, num_images=len(paths), **kw)
        res = generate(model, processor, prompt, image=paths, max_tokens=s["max_tokens"],
                       temperature=run["temperature"], verbose=False, **kw)
        latency = time.perf_counter() - t0
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "latency_s": time.perf_counter() - t0}
    return {
        "ok": True, "latency_s": latency, "answer": res.text, "finish_reason": res.finish_reason,
        "prompt_tokens": res.prompt_tokens, "completion_tokens": res.generation_tokens,
        "reasoning_tokens": None, "cost_usd": 0.0,
        "local": {"prompt_tps": res.prompt_tps, "generation_tps": res.generation_tps,
                  "peak_memory_gb": res.peak_memory},
    }


def clear_mlx() -> None:
    import mlx.core as mx
    gc.collect()
    (getattr(mx, "clear_cache", None) or mx.metal.clear_cache)()


# ---- one call, logged ----------------------------------------------------------------
def run_call(do_call, s: dict, call: int, ctx: dict) -> dict:
    run, task, frames = ctx["run"], ctx["task"], ctx["frames"]
    start = frame_start(call, run["warmup_calls"], s["images"], len(frames))
    win = window(frames, start, s["images"])
    messages = scaled(build_messages(s["kind"], task, win), ctx["scale"])
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    res = do_call(s, messages)
    c = s["candidate"]
    rec = {
        "run_id": ctx["run_id"], "candidate": c["name"], "role": c["role"], "backend": c["backend"],
        "model": c["model"], "revision": c.get("revision"), "provider": c.get("provider"),
        "reasoning": c["reasoning"], "mmmu_pro": c["mmmu_pro"], "kind": s["kind"], "images": s["images"],
        "image_scale": ctx["scale"], "call": call, "warmup": call < run["warmup_calls"],
        "frames": [f["file"] for f in win],
        "started_at": started, **res,
    }
    if res["ok"]:
        _, reason, notes = parse_answer(s["kind"], res["answer"], set(task["keys"]))
        rec.update(valid=reason is None, invalid_reason=reason, answer_notes=notes)
    else:
        rec.update(valid=False, invalid_reason="call failed", answer_notes={})
    with open(ctx["log"], "a") as f:
        f.write(json.dumps(rec) + "\n")
    lat = f"{rec['latency_s']:.2f} s" if rec.get("latency_s") is not None else "-"
    tag = "warm-up " if rec["warmup"] else ""
    print(f"  {tag}{c['name']} [{s['kind']}, {s['images']} img] call {call}: {lat}, "
          f"{'valid' if rec['valid'] else 'INVALID: ' + str(rec['invalid_reason'])}"
          + (f"  ({rec['error'][:120]})" if not res["ok"] else ""), flush=True)
    return rec


# ---- bookkeeping ---------------------------------------------------------------------
def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def write_meta(path: Path, args, config_text: str, settings: list[dict]) -> None:
    chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip()
    mem = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout.strip()
    meta = {
        "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "args": vars(args),
        "machine": {"chip": chip, "memory_gb": round(int(mem or 0) / 2**30), "macos": platform.mac_ver()[0],
                    "python": sys.version.split()[0]},
        "packages": {p: version(p) for p in ("mlx-vlm", "mlx", "httpx", "transformers")},
        "inputs": {"frames.json": sha256(FRAMES_DIR / "frames.json"),
                   **{p.name: sha256(p) for p in sorted(PROMPTS.glob("*.txt"))}},
        "settings": [{"candidate": s["candidate"]["name"], "kind": s["kind"], "images": s["images"]} for s in settings],
        "config.toml": config_text,
    }
    path.write_text(json.dumps(meta, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", choices=["openrouter", "mlx", "all"], default="all")
    ap.add_argument("--only", action="append", help="candidate name (repeatable)")
    ap.add_argument("--calls", type=int, help="measured calls per setting (default: config)")
    ap.add_argument("--warmup", type=int, help="warm-up calls per setting (default: config)")
    ap.add_argument("--render-load", action="store_true",
                    help="confirm that the test scene is rendering in a browser (?load=1) during local runs")
    ap.add_argument("--image-scale", type=float, default=1.0,
                    help="scale the 768x432 frames by this factor (0.5 = 384x216); default 1")
    ap.add_argument("--as-role", choices=["fast", "slow"],
                    help="call the candidates with this role's prompt and token limit instead of their own "
                         "(e.g. --as-role slow: fast models as slow worker)")
    ap.add_argument("--images", type=int, action="append",
                    help="only this number of images per call (repeatable; default: the role's list)")
    ap.add_argument("--max-cost-usd", type=float, default=3.0, help="stop the API run above this total cost")
    ap.add_argument("--dry-run", action="store_true", help="build all requests, call nothing")
    args = ap.parse_args()

    config_text = (E0 / "config.toml").read_text()
    config = tomllib.loads(config_text)
    run = dict(config["run"])
    if args.calls is not None:
        run["calls_per_model"] = args.calls
    if args.warmup is not None:
        run["warmup_calls"] = args.warmup
    cands = [c for c in config["candidate"] if args.backend in ("all", c["backend"])]
    if args.only:
        cands = [c for c in cands if c["name"] in args.only]
        missing = set(args.only) - {c["name"] for c in cands}
        if missing:
            sys.exit(f"unknown candidate(s): {sorted(missing)}")
    settings = settings_of(config, cands, args.as_role, args.images)
    task, frames = load_task(), load_frames()
    total = run["warmup_calls"] + run["calls_per_model"]
    for s in settings:
        if run["calls_per_model"] > len(frames) - s["images"]:
            print(f"note: {s['candidate']['name']} with {s['images']} images repeats windows "
                  f"(only {len(frames) - s['images']} distinct windows)")

    if args.dry_run:
        for s in settings:
            msgs = [build_messages(s["kind"], task, window(frames, frame_start(k, run["warmup_calls"], s["images"], len(frames)), s["images"]))
                    for k in range(total)]
            chars = len(msgs[-1][0]["content"]) + sum(len(p.get("text", "")) for p in msgs[-1][1]["content"])
            print(f"{s['candidate']['name']:40s} {s['kind']:6s} {s['images']:2d} img  {total} requests ok, "
                  f"~{chars} text chars + {s['images']} images per request")
        print(f"OPENROUTER_API_KEY {'is set' if os.environ.get('OPENROUTER_API_KEY') else 'is NOT set'}")
        return

    run_id = (dt.datetime.now().strftime("%Y%m%d-%H%M%S") + f"_{args.backend}"
              + (f"_as{args.as_role}" if args.as_role else "")
              + (f"_scale{args.image_scale:g}" if args.image_scale != 1.0 else ""))
    out = E0 / "runs" / run_id
    out.mkdir(parents=True)
    write_meta(out / "meta.json", args, config_text, settings)
    ctx = {"run": run, "task": task, "frames": frames, "run_id": run_id, "log": out / "calls.jsonl",
           "scale": args.image_scale}
    print(f"run {run_id}: {len(settings)} settings x {total} calls -> {out}")

    api = [s for s in settings if s["candidate"]["backend"] == "openrouter"]
    local = [s for s in settings if s["candidate"]["backend"] == "mlx"]

    if api:
        import httpx

        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            sys.exit("OPENROUTER_API_KEY is not set")
        rng = random.Random(0)
        spent = 0.0
        with httpx.Client(http2=False) as client:
            for k in range(total):
                order = api[:]
                rng.shuffle(order)  # interleave: a new random order of candidates in each round
                for s in order:
                    rec = run_call(lambda s_, m_: call_openrouter(client, key, s_, m_, run), s, k, ctx)
                    spent += rec.get("cost_usd") or 0.0
                    if spent > args.max_cost_usd:
                        sys.exit(f"stopped: API cost {spent:.3f} USD > --max-cost-usd {args.max_cost_usd}")
        print(f"API cost of this run: {spent:.4f} USD")

    if local:
        if not args.render_load:
            print("WARNING: local run without --render-load; latency will be lower than with the simulation running")
        from mlx_vlm import load

        for cand in dict.fromkeys(s["candidate"]["name"] for s in local):
            cand_settings = [s for s in local if s["candidate"]["name"] == cand]
            c = cand_settings[0]["candidate"]
            t0 = time.perf_counter()
            model, processor = load(c["model"], revision=c["revision"])
            print(f"loaded {cand} in {time.perf_counter() - t0:.1f} s", flush=True)
            for s in cand_settings:
                for k in range(total):
                    run_call(lambda s_, m_: call_mlx(model, processor, s_, m_, run), s, k, ctx)
            del model, processor
            clear_mlx()
    print(f"done: {ctx['log']}")


if __name__ == "__main__":
    main()
