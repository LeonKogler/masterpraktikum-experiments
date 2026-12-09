"""Tiny local server for recording E0 test frames.

Serves E0/experiments/ over HTTP and accepts POST /save/<name> from the scene page
(experiments/scene/test_room.html?save=1), writing the body to
experiments/frames/test_room/<name>. Only names like frame_00.png or frames.json are
accepted, so the page cannot write anywhere else.

Run from the repository root, then open the page in a browser:
    python3 E0/scripts/capture_server.py            # serves on http://localhost:8765
    open "http://localhost:8765/scene/test_room.html?save=1"
"""

from __future__ import annotations

import argparse
import functools
import re
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "experiments"
OUT = ROOT / "frames" / "test_room"
NAME = re.compile(r"^(frame_\d{2}\.png|frames\.json)$")


class Handler(SimpleHTTPRequestHandler):
    def do_POST(self):  # noqa: N802 (http.server naming)
        name = self.path.removeprefix("/save/")
        if not self.path.startswith("/save/") or not NAME.match(name):
            self.send_error(400, "bad name")
            return
        size = int(self.headers.get("Content-Length", 0))
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / name).write_bytes(self.rfile.read(size))
        self.send_response(204)
        self.end_headers()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    handler = functools.partial(Handler, directory=str(ROOT))
    print(f"serving {ROOT} on http://localhost:{args.port}  (frames -> {OUT})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()


if __name__ == "__main__":
    main()
