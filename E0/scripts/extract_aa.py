"""Turn the saved Artificial Analysis leaderboard page into a flat CSV.

The page is a Next.js app; its model table is embedded as JSON inside
`self.__next_f.push([1, "..."])` chunks. Each model variant is one object with
`scores["mmmu-pro"]`, prices, `outputSpeed`, `timeToFirstToken` and
`timeToFirstAnswerToken`.

Usage (from the repository root):
    python3 -I E0/scripts/extract_aa.py E0/data/raw/aa_leaderboard_models_2026-12-02.html E0/data/aa_models_2026-12-02.csv
"""

from __future__ import annotations

import csv
import json
import re
import sys

FIELDS = [
    "name", "release_slug", "creator", "is_reasoning", "is_open_weights",
    "param_class", "params_total_b", "params_active_b", "mmmu_pro",
    "price_in_usd_per_1m", "price_out_usd_per_1m", "output_speed_tok_s",
    "ttft_s", "ttfat_s", "deprecated", "aa_url",
]


def flight_text(html: str) -> str:
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html, flags=re.S)
    return "".join(json.loads('"' + c + '"') for c in chunks)


def records(text: str) -> list[dict]:
    dec = json.JSONDecoder()
    out, seen = [], set()
    for m in re.finditer(r'\{"id":"[0-9a-f-]{36}","release"', text):
        try:
            obj, _ = dec.raw_decode(text, m.start())
        except json.JSONDecodeError:
            continue
        if obj["id"] not in seen:
            seen.add(obj["id"])
            out.append(obj)
    return out


def param_counts(name: str) -> tuple[float | None, float | None]:
    """Total and active parameters in billions, read from the model name.

    "Gemma 4 26B A4B" -> (26, 4); "Gemma 4 E4B" -> (None, 4) (E = effective);
    "Qwen3.5 9B" -> (9, 9). Names without a size give (None, None).
    """
    base = re.sub(r"\(.*?\)", "", name)
    eff = re.search(r"\bE(\d+(?:\.\d+)?)B\b", base)
    if eff:
        return None, float(eff.group(1))
    sizes = re.findall(r"(?<![A-Za-z])(\d+(?:\.\d+)?)B\b", base)
    active = re.search(r"\bA(\d+(?:\.\d+)?)B\b", base)
    total = float(sizes[0]) if sizes else None
    act = float(active.group(1)) if active else total
    return total, act


def main(src: str, dst: str) -> None:
    text = flight_text(open(src, encoding="utf-8").read())
    rows = []
    for r in records(text):
        total, active = param_counts(r["name"])
        rows.append({
            "name": r["name"],
            "release_slug": r["release"]["slug"],
            "creator": r.get("modelCreatorName"),
            "is_reasoning": r.get("isReasoning"),
            "is_open_weights": r.get("isOpenWeights"),
            "param_class": r.get("paramClass"),
            "params_total_b": total,
            "params_active_b": active,
            "mmmu_pro": (r.get("scores") or {}).get("mmmu-pro"),
            "price_in_usd_per_1m": r.get("price1mInputTokens"),
            "price_out_usd_per_1m": r.get("price1mOutputTokens"),
            "output_speed_tok_s": r.get("outputSpeed"),
            "ttft_s": r.get("timeToFirstToken"),
            "ttfat_s": r.get("timeToFirstAnswerToken"),
            "deprecated": r.get("deprecated"),
            "aa_url": "https://artificialanalysis.ai/models/" + r["release"]["slug"],
        })
    rows.sort(key=lambda x: (x["mmmu_pro"] is None, -(x["mmmu_pro"] or 0)))
    with open(dst, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    n_mmmu = sum(r["mmmu_pro"] is not None for r in rows)
    n_perf = sum(r["mmmu_pro"] is not None and r["ttfat_s"] is not None for r in rows)
    print(f"{len(rows)} variants, {n_mmmu} with MMMU-Pro, {n_perf} with MMMU-Pro and latency -> {dst}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
