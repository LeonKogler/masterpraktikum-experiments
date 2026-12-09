"""Serve the web app: human play, agent runs and their results.

    uv run python -m rapid3d.serve            # then open http://127.0.0.1:8780/

Human results land in runs/human/<participant>/<task>/. Agents (rapid3d/agents/) are started
from the agent view (#/agent); their batches land in runs/agent/ and are shown at #/results.
"""

from __future__ import annotations

import argparse
import asyncio
import errno

from .gateway import Gateway


async def main(port: int) -> None:
    async with Gateway(port=port) as gw:
        print(f"RAPID-3D on {gw.url}  (agents: {gw.agent_url})", flush=True)
        while True:
            page = await gw.page()
            print(f"agent page connected ({page.page_id})", flush=True)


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
