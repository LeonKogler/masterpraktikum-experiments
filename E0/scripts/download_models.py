"""Download the local (MLX) models listed in E0/config.toml, at their pinned commits.

The weights go to the normal Hugging Face cache (~/.cache/huggingface/hub), where mlx-vlm
finds them again. Already downloaded files are skipped, so the script can simply be rerun.
About 25 GB in total.

Run from E0/:
    uv run python scripts/download_models.py            # all local models
    uv run python scripts/download_models.py --only "Qwen3.5 0.8B"
"""

from __future__ import annotations

import argparse
import os
import tomllib
from pathlib import Path

# Plain HTTP downloads: the newer Xet transfer stalled for good on 2 Dec 2026 (MiniCPM-V).
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from huggingface_hub import snapshot_download  # noqa: E402

E0 = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="download only the candidate with this name")
    args = ap.parse_args()
    config = tomllib.loads((E0 / "config.toml").read_text())
    local = [c for c in config["candidate"] if c["backend"] == "mlx"]
    if args.only:
        local = [c for c in local if c["name"] == args.only]
    # smallest first, so the first models are usable early
    for c in sorted(local, key=lambda c: c.get("mmmu_pro", 0)):
        print(f"== {c['name']}: {c['model']} @ {c['revision'][:10]}", flush=True)
        path = snapshot_download(repo_id=c["model"], revision=c["revision"])
        size = sum(f.stat().st_size for f in Path(path).rglob("*") if f.is_file())
        print(f"   done: {size / 1e9:.2f} GB in {path}", flush=True)


if __name__ == "__main__":
    main()
