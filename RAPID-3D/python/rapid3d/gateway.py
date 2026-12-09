"""The gateway: the Python side of the platform interface.

One aiohttp server does three things:
  /            serves the built web app (web/dist), so humans can play and the agent page loads
  /ws          the WebSocket the agent page (#/agent) connects to
  /api/results human-baseline logs posted by the play view, written to runs/human/

An agent harness uses it like this (see demo_agent.py):

    async with Gateway() as gw:
        print("open", gw.agent_url)
        page = await gw.page()                       # waits until the agent page connects
        info = await page.reset("test_room", seed=1)  # the clock starts at once
        frame = await page.observe()                  # Frame(frame_id, tick, time_ms, png)
        result = await page.act([["w", 400]])         # applied at the next tick
        await page.log({"type": "model_call", ...})   # into the same tick-stamped log
        end = await page.episode_end()

The page owns the clock: every answer carries the tick at which it happened. The gateway
stores, per agent episode, runs/agent/<time>_<task>_seed<k>/ with every frame sent
(frames/<id>_t<tick>.png), reset.json and, at the end, log.json (the page's full event log).
"""

from __future__ import annotations

import asyncio
import base64
import itertools
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

ROOT = Path(__file__).resolve().parents[2]
WEB_DIST = ROOT / "web" / "dist"
RUNS = ROOT / "runs"
SAFE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class PlatformError(RuntimeError):
    """The page refused a request (e.g. unknown task, no running episode)."""


class EpisodeEnded(RuntimeError):
    """The episode ended while the agent was waiting."""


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
        self.run_dir: Path | None = None
        self.end: dict | None = None
        self.deaths = 0
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future] = {}
        self._cond = asyncio.Condition()
        self._done_tick = -1
        self._end_event = asyncio.Event()

    # ---- requests ------------------------------------------------------------------------
    async def request(self, op: str, **kw: Any) -> dict:
        rid = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        await self.ws.send_str(json.dumps({"id": rid, "op": op, **kw}))
        msg = await fut
        if not msg.get("ok"):
            raise PlatformError(msg.get("error", "unknown error"))
        return msg

    async def reset(self, task: str, seed: int, speed: float = 1, meta: dict | None = None) -> dict:
        """Start a new episode; the world starts running at once."""
        async with self._cond:
            self.end = None
            self.deaths = 0
            self._done_tick = -1
            self._end_event.clear()
        stamp = time.strftime("%Y%m%d-%H%M%S")
        run_dir = self.runs / "agent" / f"{stamp}_{task}_seed{seed}"
        n = 2
        while run_dir.exists():
            run_dir = self.runs / "agent" / f"{stamp}_{task}_seed{seed}_{n}"
            n += 1
        info = await self.request("reset", task=task, seed=seed, speed=speed, meta=meta or {})
        run_dir.mkdir(parents=True)
        (run_dir / "frames").mkdir()
        info = {k: v for k, v in info.items() if k not in ("id", "ok")}
        (run_dir / "reset.json").write_text(json.dumps({**info, "meta": meta or {}}, indent=1))
        self.run_dir = run_dir
        return info

    async def observe(self) -> Frame:
        """Take a frame now. The frame is also saved in the run folder."""
        m = await self.request("observe")
        png = base64.b64decode(m["png_b64"])
        path = None
        if self.run_dir:
            path = self.run_dir / "frames" / f"{m['frame_id']:05d}_t{m['tick']}.png"
            path.write_bytes(png)
        return Frame(m["frame_id"], m["tick"], m["time_ms"], png, path)

    async def act(self, actions: Any) -> dict:
        """Replace the running action list. Returns valid, error, received_tick, applies_tick,
        ends_tick. An invalid list is executed as no action."""
        m = await self.request("act", actions=actions)
        return {k: v for k, v in m.items() if k not in ("id", "ok")}

    async def log(self, event: dict) -> int:
        """Add an agent event (e.g. a model call with tokens, latency, cost) to the episode log.
        Returns the tick at which it was logged."""
        return (await self.request("log", event=event))["tick"]

    async def status(self) -> dict:
        return await self.request("status")

    async def abort(self) -> None:
        await self.request("abort")

    async def wait_actions_done(self, after_tick: int, timeout: float | None = None) -> int:
        """Wait until a list that started at `after_tick` or later has run out. Returns the tick.
        Raises EpisodeEnded if the episode ends first."""
        async def wait() -> int:
            async with self._cond:
                await self._cond.wait_for(lambda: self._done_tick >= after_tick or self.end is not None)
                if self._done_tick >= after_tick:
                    return self._done_tick
                raise EpisodeEnded(self.end["reason"] if self.end else "ended")
        return await asyncio.wait_for(wait(), timeout)

    async def episode_end(self, timeout: float | None = None) -> dict:
        """Wait for the end of the episode; returns {reason, tick, time_ms, success, deaths}."""
        await asyncio.wait_for(self._end_event.wait(), timeout)
        assert self.end is not None
        return self.end

    # ---- incoming messages -----------------------------------------------------------------
    async def _on_message(self, msg: dict) -> None:
        if "id" in msg and msg["id"] in self._pending:
            fut = self._pending.pop(msg["id"])
            if not fut.done():
                fut.set_result(msg)
            return
        ev = msg.get("event")
        if ev == "actions_done":
            async with self._cond:
                self._done_tick = max(self._done_tick, msg["tick"])
                self._cond.notify_all()
        elif ev == "death":
            self.deaths = msg.get("deaths", self.deaths + 1)
        elif ev == "episode_end":
            if self.run_dir:
                (self.run_dir / "log.json").write_text(json.dumps(msg["log"]))
                (self.run_dir / "end.json").write_text(json.dumps(msg["end"], indent=1))
            async with self._cond:
                self.end = msg["end"]
                self._cond.notify_all()
            self._end_event.set()

    def _closed(self) -> None:
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(ConnectionError("agent page disconnected"))
        self._pending.clear()


class Gateway:
    def __init__(self, host: str = "127.0.0.1", port: int = 8780, web_dist: Path = WEB_DIST, runs: Path = RUNS):
        self.host, self.port = host, port
        self.web_dist, self.runs = web_dist, runs
        self._pages: asyncio.Queue[Page] = asyncio.Queue()
        self._runner: web.AppRunner | None = None
        self._sockets: set[web.WebSocketResponse] = set()
        self.app = web.Application(client_max_size=64 * 2**20)
        self.app.router.add_get("/ws", self._ws)
        self.app.router.add_post("/api/results", self._results)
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

    async def stop(self) -> None:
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
                    await self._pages.put(page)
                    continue
                await page._on_message(msg)
        finally:
            self._sockets.discard(ws)
            if page:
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
