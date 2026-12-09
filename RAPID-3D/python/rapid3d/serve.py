"""Serve the web app for human players and save their results.

    uv run python -m rapid3d.serve            # then open http://127.0.0.1:8780/

Human results land in runs/human/<participant>/<task>/. Agent pages that connect are only
listed here; agents run their own gateway (see demo_agent.py).
"""

from __future__ import annotations

import argparse
import errno
import asyncio

from .gateway import Gateway


async def main(port: int) -> None:
    async with Gateway(port=port) as gw:
        print(f"RAPID-3D on {gw.url}  (human play; results -> {gw.runs / 'human'})", flush=True)
        while True:
            page = await gw.page()
            print(f"agent page connected (platform {page.hello.get('platform_version')}); nothing drives it here", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8780)
    port = ap.parse_args().port
    try:
        asyncio.run(main(port))
    except KeyboardInterrupt:
        pass
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        raise SystemExit(f"port {port} is already in use (see `lsof -nP -iTCP:{port} -sTCP:LISTEN`); "
                         f"start with --port <other>") from None
