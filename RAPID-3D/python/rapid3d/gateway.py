"""The gateway: the Python side of the platform interface.

One aiohttp server does four things:
  /             serves the built web app (web/dist), so humans can play and the agent page loads
  /ws           the WebSocket the agent page (#/agent) connects to
  /api/results  human-baseline logs posted by the play view, written to runs/human/
  /api/agents, /api/batches, /api/sweeps
                the agents in rapid3d/agents/, batches of their episodes and sweeps (many
                batches, every combination of some options), started and watched from the
                web app (batch.py, sweep.py)

An agent is an async function `agent(page, info)` that uses the four methods of `Page`:

    info  = await page.reset(task, seed)          # done for you by run_episode
    frame = await page.observe()                  # Frame(frame_id, tick, time_ms, png)
    frame = await page.observe(sample=True)       # the same, kept only if page.save_frame(frame)
    tick  = await page.act(["w"], yaw=-30)        # hold w from the next tick on, turn once
    tick  = await page.log({"type": "model_call", ...})   # into the same tick-stamped log

and `run_episode` runs it for one episode:

    async with Gateway() as gw:
        print("open", gw.agent_url)
        page = await gw.page()                    # waits until the agent page connects
        end = await run_episode(page, agent, "test_room", seed=1)

The episode ends on its own (success or time limit). run_episode then cancels the agent, so
the agent needs no code for the end. If an agent call meets an ended episode, it raises
EpisodeEnded, which run_episode also treats as a normal end.

The page owns the clock: every answer carries the tick at which it happened. The gateway
stores, per agent episode, runs/agent/<time>_<task>_seed<k>/ with every frame sent
(frames/<id>_t<tick>.png), reset.json and, at the end, log.json (the page's full event log)
and end.json.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import itertools
import json
import re
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

ROOT = Path(__file__).resolve().parents[2]
WEB_DIST = ROOT / "web" / "dist"
RUNS = ROOT / "runs"
SAFE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")  # batch ids hold agent, options and task names


class PlatformError(RuntimeError):
    """The page refused a request (e.g. unknown task or key)."""


class EpisodeEnded(RuntimeError):
    """The episode has ended; `end` holds reason, tick, time_ms, success, deaths."""

    def __init__(self, end: dict | None):
        super().__init__(f"episode ended: {end['reason'] if end else 'unknown'}")
        self.end = end


@dataclass
class Frame:
    frame_id: int
    tick: int
    time_ms: int
    png: bytes
    path: Path | None


class Page:
    """One connected agent page. All calls are coroutines; several may be in flight at once
    (R4: the agent can act while a model call is pending)."""

    def __init__(self, ws: web.WebSocketResponse, runs: Path, hello: dict):
        self.ws = ws
        self.hello = hello
        self.runs = runs
        self.page_id = str(hello.get("page_id") or id(self))
        self.run_dir: Path | None = None
        self.end: dict | None = None
        self.busy = False                 # an episode or batch is running on this page
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future] = {}
        self._ended = asyncio.Event()

    # ---- the agent's four methods -------------------------------------------------------
    async def reset(self, task: str, seed: int, speed: float = 1, meta: dict | None = None,
                    run_dir: Path | None = None) -> dict:
        """Start a new episode (aborting a running one); the world starts running at once.
        Returns the task info (id, title, sentence, keys, time_limit_s), seed, speed, tick_hz,
        frame size and the start tick. The episode is stored in run_dir (default
        runs/agent/<time>_<task>_seed<k>/)."""
        if run_dir is None:
            stamp = time.strftime("%Y%m%d-%H%M%S")
            run_dir = self.runs / "agent" / f"{stamp}_{task}_seed{seed}"
            n = 2
            while run_dir.exists():
                run_dir = self.runs / "agent" / f"{stamp}_{task}_seed{seed}_{n}"
                n += 1
        info = await self._request("reset", task=task, seed=seed, speed=speed, meta=meta or {})
        # the end of an episode this reset aborted arrives before this answer, so clear it now
        self.end = None
        self._ended.clear()
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "frames").mkdir(exist_ok=True)
        (run_dir / "reset.json").write_text(json.dumps({**info, "meta": meta or {}}, indent=1))
        self.run_dir = run_dir
        return info

    async def observe(self, sample: bool = False) -> Frame:
        """Take a frame now. The frame is also saved in the run folder, unless `sample` is set:
        a frame taken in the background, in case it is needed later (the log marks it with
        sample: true). Save such a frame with save_frame once it is sent to a model."""
        m = await self._request("observe", **({"sample": True} if sample else {}))
        f = Frame(m["frame_id"], m["tick"], m["time_ms"], base64.b64decode(m["png_b64"]), None)
        if not sample:
            self.save_frame(f)
        return f

    def save_frame(self, f: Frame) -> None:
        """Save a frame in the run folder (frames/<id>_t<tick>.png), if it is not saved yet."""
        if f.path is None and self.run_dir:
            f.path = self.run_dir / "frames" / f"{f.frame_id:05d}_t{f.tick}.png"
            f.path.write_bytes(f.png)

    async def act(self, keys: Iterable[str] = (), yaw: float = 0, pitch: float = 0) -> int:
        """Hold exactly these keys from the next tick on, until the next act (an empty list
        releases everything), and turn the view once by yaw and pitch in degrees (negative yaw
        turns left, positive pitch looks up). Returns the tick at which it applies.
        Raises PlatformError for a key the task does not have."""
        return (await self._request("act", keys=list(keys), yaw=yaw, pitch=pitch))["applies_tick"]

    async def log(self, event: dict) -> int:
        """Add an agent event (e.g. a model call with tokens, latency, cost) to the episode log.
        Returns the tick at which it was logged."""
        return (await self._request("log", event=event))["tick"]

    # ---- used by run_episode ----------------------------------------------------------------
    async def wait_end(self, timeout: float | None = None) -> dict:
        """Wait for the end of the episode; returns {reason, tick, time_ms, success, deaths}."""
        await asyncio.wait_for(self._ended.wait(), timeout)
        assert self.end is not None
        return self.end

    async def _abort(self) -> None:
        with contextlib.suppress(EpisodeEnded, PlatformError):
            await self._request("abort")

    # ---- protocol ---------------------------------------------------------------------------
    async def _request(self, op: str, **kw: Any) -> dict:
        rid = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        await self.ws.send_str(json.dumps({"id": rid, "op": op, **kw}))
        msg = await fut
        if msg.get("ended"):
            raise EpisodeEnded(self.end)
        if not msg.get("ok"):
            raise PlatformError(msg.get("error", "unknown error"))
        return {k: v for k, v in msg.items() if k not in ("id", "ok")}

    async def _on_message(self, msg: dict) -> None:
        if "id" in msg and msg["id"] in self._pending:
            fut = self._pending.pop(msg["id"])
            if not fut.done():
                fut.set_result(msg)
            return
        if msg.get("event") == "episode_end":
            if self.run_dir:
                (self.run_dir / "log.json").write_text(json.dumps(msg["log"]))
                (self.run_dir / "end.json").write_text(json.dumps(msg["end"], indent=1))
            self.end = msg["end"]
            self._ended.set()

    def _closed(self) -> None:
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(ConnectionError("agent page disconnected"))
        self._pending.clear()


Agent = Callable[[Page, dict], Awaitable[None]]


async def run_episode(page: Page, agent: Agent, task: str, seed: int, speed: float = 1,
                      meta: dict | None = None, run_dir: Path | None = None) -> dict:
    """Run one episode: reset, then `await agent(page, info)` until the episode ends.

    - When the episode ends (success or time limit), the agent is cancelled wherever it is,
      also in the middle of a model call. It needs no code for the end.
    - If the agent returns early, the episode runs on to its end with nothing held.
    - If the agent raises, the episode is aborted (its log is still saved) and the error is
      raised here.
    Returns {reason, tick, time_ms, success, deaths}; the run folder is page.run_dir.
    """
    info = await page.reset(task, seed=seed, speed=speed, meta=meta, run_dir=run_dir)
    page.busy = True
    agent_task = asyncio.create_task(agent(page, info))
    end_task = asyncio.create_task(page.wait_end())
    try:
        await asyncio.wait({agent_task, end_task}, return_when=asyncio.FIRST_COMPLETED)
        if not agent_task.done():
            agent_task.cancel()
        try:
            await agent_task
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():  # run_episode itself is being cancelled
                raise
        except EpisodeEnded:
            pass
        except Exception:
            if not end_task.done():
                await page._abort()
                await end_task
            raise
        if not end_task.done():                      # the agent returned early
            with contextlib.suppress(EpisodeEnded):
                await page.act([])
        return await end_task
    finally:
        page.busy = False
        for t in (agent_task, end_task):
            t.cancel()


class Gateway:
    def __init__(self, host: str = "127.0.0.1", port: int = 8780, web_dist: Path = WEB_DIST, runs: Path = RUNS):
        self.host, self.port = host, port
        self.web_dist, self.runs = web_dist, runs
        self._pages: asyncio.Queue[Page] = asyncio.Queue()
        self.pages: dict[str, Page] = {}             # connected agent pages by page_id
        self.batches: dict[str, asyncio.Task] = {}   # running batches by id
        self.sweeps: dict[str, asyncio.Task] = {}    # running sweeps by id (task.state: the sweep dict)
        self._runner: web.AppRunner | None = None
        self._sockets: set[web.WebSocketResponse] = set()
        self.app = web.Application(client_max_size=64 * 2**20)
        self.app.router.add_get("/ws", self._ws)
        self.app.router.add_post("/api/results", self._results)
        self.app.router.add_get("/api/agents", self._agents)
        self.app.router.add_get("/api/batches", self._batches)
        self.app.router.add_post("/api/batches", self._start_batch)
        self.app.router.add_get("/api/batches/{id}", self._batch)
        self.app.router.add_post("/api/batches/{id}/stop", self._stop_batch)
        self.app.router.add_get("/api/batches/{id}/files/{path:.+}", self._batch_file)
        self.app.router.add_get("/api/sweeps", self._sweeps)
        self.app.router.add_post("/api/sweeps", self._start_sweep)
        self.app.router.add_get("/api/sweeps/{id}", self._sweep)
        self.app.router.add_post("/api/sweeps/{id}/stop", self._stop_sweep)
        self.app.router.add_get("/", self._index)
        if (web_dist / "assets").is_dir():
            self.app.router.add_static("/assets", web_dist / "assets")

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/"

    @property
    def agent_url(self) -> str:
        return f"{self.url}#/agent"

    async def start(self) -> None:
        self._runner = web.AppRunner(self.app, access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, self.host, self.port).start()

    @property
    def batch_root(self) -> Path:
        return self.runs / "agent"

    @property
    def sweep_root(self) -> Path:
        return self.runs / "sweeps"

    def running_batches(self) -> set[str]:
        """Ids of the batches running now: alone or as part of a sweep."""
        out = set(self.batches)
        for t in self.sweeps.values():
            st = getattr(t, "state", {})
            if st.get("current") is not None:
                out.add(st["items"][st["current"]]["batch"])
        return out

    def page_taken(self, page: Page) -> bool:
        return page.busy or any(getattr(t, "page_id", None) == page.page_id
                                for t in [*self.batches.values(), *self.sweeps.values()])

    async def stop(self) -> None:
        for t in [*self.batches.values(), *self.sweeps.values()]:
            t.cancel()
        for ws in list(self._sockets):
            await ws.close()
        if self._runner:
            await self._runner.cleanup()

    async def __aenter__(self) -> Gateway:
        await self.start()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.stop()

    async def page(self, timeout: float | None = None) -> Page:
        """Wait for the next agent page to connect."""
        return await asyncio.wait_for(self._pages.get(), timeout)

    # ---- handlers ----------------------------------------------------------------------------
    async def _index(self, _req: web.Request) -> web.StreamResponse:
        index = self.web_dist / "index.html"
        if not index.exists():
            return web.Response(text="web/dist not built: run `npm run build` in RAPID-3D/web", status=503)
        return web.FileResponse(index, headers={"Cache-Control": "no-store"})

    async def _ws(self, req: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(max_msg_size=64 * 2**20, heartbeat=20)
        await ws.prepare(req)
        self._sockets.add(ws)
        page: Page | None = None
        try:
            async for raw in ws:
                if raw.type != WSMsgType.TEXT:
                    continue
                msg = json.loads(raw.data)
                if page is None:
                    if msg.get("event") != "hello":
                        continue
                    page = Page(ws, self.runs, msg)
                    self.pages[page.page_id] = page
                    await self._pages.put(page)
                    continue
                await page._on_message(msg)
        finally:
            self._sockets.discard(ws)
            if page:
                if self.pages.get(page.page_id) is page:
                    del self.pages[page.page_id]
                page._closed()
        return ws

    async def _results(self, req: web.Request) -> web.Response:
        body = await req.json()
        who, task, seed = str(body.get("participant", "")), str(body.get("task", "")), body.get("seed")
        if not SAFE.match(who) or not SAFE.match(task) or not isinstance(seed, int):
            return web.json_response({"error": "participant and task must be [A-Za-z0-9_.-], seed an integer"}, status=400)
        folder = self.runs / "human" / who / task
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}_seed{seed}.json"
        path.write_text(json.dumps(body))
        return web.json_response({"path": str(path.relative_to(self.runs.parent))})

    # ---- agents and batches -------------------------------------------------------------------
    async def _agents(self, _req: web.Request) -> web.Response:
        from .agents import discover
        return web.json_response([a.public() for a in discover().values()])

    async def _batches(self, _req: web.Request) -> web.Response:
        from .batch import list_batches
        return web.json_response(list_batches(self.batch_root, self.running_batches()))

    def _batch_dir(self, batch_id: str) -> Path | None:
        d = self.batch_root / batch_id
        return d if SAFE.match(batch_id) and (d / "batch.json").exists() else None

    async def _batch(self, req: web.Request) -> web.Response:
        d = self._batch_dir(req.match_info["id"])
        if d is None:
            return web.json_response({"error": "no such batch"}, status=404)
        from .batch import needs_refresh, refresh_stats
        b = json.loads((d / "batch.json").read_text())
        if b.get("status") == "running" and b["id"] not in self.running_batches():
            b["status"] = "interrupted"          # the server was restarted while it ran
        if needs_refresh(b):                     # written before the statistics: compute them once
            b = await asyncio.to_thread(refresh_stats, d, b)
        return web.json_response(b)

    async def _batch_file(self, req: web.Request) -> web.StreamResponse:
        d = self._batch_dir(req.match_info["id"])
        f = (d / req.match_info["path"]).resolve() if d else None
        if f is None or not f.is_relative_to(d.resolve()) or not f.is_file():
            return web.json_response({"error": "no such file"}, status=404)
        return web.FileResponse(f)

    async def _start_batch(self, req: web.Request) -> web.Response:
        from .batch import new_batch_dir, run_batch
        body = await req.json()
        agent, task = str(body.get("agent", "")), str(body.get("task", ""))
        runs, seed, speed = body.get("runs"), body.get("seed", 1), body.get("speed", 1)
        if not SAFE.match(agent) or not SAFE.match(task):
            return web.json_response({"error": "agent and task must be [A-Za-z0-9_.-]"}, status=400)
        if not (isinstance(runs, int) and 1 <= runs <= 1000 and isinstance(seed, int)
                and isinstance(speed, (int, float)) and speed > 0):
            return web.json_response({"error": "runs must be 1-1000, seed an integer, speed > 0"}, status=400)
        page = self.pages.get(str(body.get("page_id")))
        if page is None:
            return web.json_response({"error": "this agent page is not connected to the gateway"}, status=409)
        if task not in page.hello.get("tasks", []):
            return web.json_response({"error": f"unknown task {task}"}, status=400)
        if self.page_taken(page):
            return web.json_response({"error": "this page is already running a batch"}, status=409)
        from .agents import discover
        found = discover().get(agent)
        if found is None or found.play is None:
            return web.json_response({"error": f"agent {agent} " + (f"cannot be loaded: {found.error}" if found else "not found")}, status=400)
        try:
            params = found.check_params(body.get("params"))
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        folder = new_batch_dir(self.batch_root, agent, task, params)
        t = asyncio.create_task(run_batch(page, agent, task, runs, seed, folder, speed=speed, params=params))
        t.page_id = page.page_id  # type: ignore[attr-defined]
        self.batches[folder.name] = t
        t.add_done_callback(lambda _t, k=folder.name: self.batches.pop(k, None))
        return web.json_response({"id": folder.name})

    async def _stop_batch(self, req: web.Request) -> web.Response:
        t = self.batches.get(req.match_info["id"])
        if t is None:
            return web.json_response({"error": "batch is not running"}, status=404)
        t.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await t
        return web.json_response({"stopped": True})

    # ---- sweeps -------------------------------------------------------------------------------
    async def _sweeps(self, _req: web.Request) -> web.Response:
        from .sweep import list_sweeps
        return web.json_response(list_sweeps(self.sweep_root, set(self.sweeps)))

    async def _sweep(self, req: web.Request) -> web.Response:
        from .sweep import load_sweep
        sid = req.match_info["id"]
        d = self.sweep_root / sid
        if not SAFE.match(sid) or not (d / "sweep.json").exists():
            return web.json_response({"error": "no such sweep"}, status=404)
        s = await asyncio.to_thread(load_sweep, d, self.batch_root, set(self.sweeps), self.running_batches())
        return web.json_response(s)

    async def _start_sweep(self, req: web.Request) -> web.Response:
        from .agents import discover
        from .sweep import new_sweep_dir, plan, run_sweep
        body = await req.json()
        agent, tasks, grid = str(body.get("agent", "")), body.get("tasks"), body.get("grid") or {}
        runs, seed, speed = body.get("runs"), body.get("seed", 101), body.get("speed", 1)
        if not SAFE.match(agent) or not isinstance(tasks, list) or not all(isinstance(t, str) and SAFE.match(t) for t in tasks):
            return web.json_response({"error": "agent must be a name and tasks a list of task ids"}, status=400)
        if not isinstance(grid, dict) or not all(isinstance(v, list) for v in grid.values()):
            return web.json_response({"error": "grid must map option names to lists of values"}, status=400)
        if not (isinstance(runs, int) and 1 <= runs <= 1000 and isinstance(seed, int)
                and isinstance(speed, (int, float)) and speed > 0):
            return web.json_response({"error": "runs must be 1-1000, seed an integer, speed > 0"}, status=400)
        page = self.pages.get(str(body.get("page_id")))
        if page is None:
            return web.json_response({"error": "this agent page is not connected to the gateway"}, status=409)
        unknown = [t for t in tasks if t not in page.hello.get("tasks", [])]
        if unknown:
            return web.json_response({"error": f"unknown task(s) {', '.join(unknown)}"}, status=400)
        if self.page_taken(page):
            return web.json_response({"error": "this page is already running a batch or sweep"}, status=409)
        found = discover().get(agent)
        if found is None or found.play is None:
            return web.json_response({"error": f"agent {agent} " + (f"cannot be loaded: {found.error}" if found else "not found")}, status=400)
        try:
            items = plan(found, grid, tasks)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        folder = new_sweep_dir(self.sweep_root, agent)
        state: dict = {}
        t = asyncio.create_task(run_sweep(page, agent, items, runs, seed, folder, self.batch_root,
                                          speed=speed, grid=grid, state=state))
        t.page_id = page.page_id  # type: ignore[attr-defined]
        t.state = state           # type: ignore[attr-defined]
        self.sweeps[folder.name] = t
        t.add_done_callback(lambda _t, k=folder.name: self.sweeps.pop(k, None))
        return web.json_response({"id": folder.name, "items": len(items)})

    async def _stop_sweep(self, req: web.Request) -> web.Response:
        t = self.sweeps.get(req.match_info["id"])
        if t is None:
            return web.json_response({"error": "sweep is not running"}, status=404)
        t.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await t
        return web.json_response({"stopped": True})
