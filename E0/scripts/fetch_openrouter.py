"""Fetch OpenRouter per-provider speed and price for the AA models that have an MMMU-Pro score.

Sources (public, no API key; these are the endpoints the openrouter.ai model pages use,
not the documented API, so they may change):
  /api/frontend/v1/public/benchmarks/artificial-analysis/all   AA model name -> OpenRouter permaslug
  /api/frontend/v1/public/stats/endpoint?latencyMetric=latency  per provider: p50/p75/p90 time to
                                                                first token (ms), p50 throughput
                                                                (tok/s), prices; last week of real
                                                                OpenRouter traffic, mostly text
  /api/v1/models                                                input modalities (image or not)

Raw JSON goes to data/raw/openrouter_<date>/, the flat table to data/openrouter_<date>.csv
(one row per AA variant x provider endpoint).

Run from the repository root:
    python3 -I E0/scripts/fetch_openrouter.py E0/data/aa_models_2026-12-02.csv 2026-12-02
"""

from __future__ import annotations

import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://openrouter.ai"
UA = {"User-Agent": "Mozilla/5.0 (research script; model selection)"}


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main(aa_csv: str, date_tag: str) -> None:
    root = Path(aa_csv).resolve().parent
    raw = root / "raw" / f"openrouter_{date_tag}"
    raw.mkdir(parents=True, exist_ok=True)

    aa_map = get(BASE + "/api/frontend/v1/public/benchmarks/artificial-analysis/all")
    (raw / "aa_mapping.json").write_text(json.dumps(aa_map))
    models = get(BASE + "/api/v1/models")
    (raw / "models.json").write_text(json.dumps(models))

    perma_of = {}
    for r in aa_map["data"]:
        if r.get("aa_name") and r.get("permaslug"):
            perma_of.setdefault(r["aa_name"], r["permaslug"])
    image_ok = {m.get("canonical_slug"): "image" in (m.get("architecture", {}).get("input_modalities") or [])
                for m in models["data"]}

    aa_rows = [r for r in csv.DictReader(open(aa_csv, encoding="utf-8")) if r["mmmu_pro"]]
    stats_cache: dict[str, list] = {}
    out, missing = [], []
    for r in aa_rows:
        perma = perma_of.get(r["name"])
        if not perma:
            missing.append(r["name"])
            continue
        if perma not in stats_cache:
            q = urllib.parse.urlencode({"latencyMetric": "latency", "perfWorkload": "text_generation",
                                        "permaslug": perma, "variant": "standard"})
            try:
                data = get(f"{BASE}/api/frontend/v1/public/stats/endpoint?{q}").get("data", [])
            except Exception as e:  # noqa: BLE001 - keep going, record the miss
                print("  failed", perma, e)
                data = []
            stats_cache[perma] = data
            (raw / (perma.replace("/", "__") + ".json")).write_text(json.dumps(data))
            time.sleep(0.4)
        for e in stats_cache[perma]:
            s = e.get("stats") or {}
            if not s.get("p50_latency") or not s.get("p50_throughput"):
                continue
            p = e.get("pricing") or {}
            out.append({
                "aa_name": r["name"], "permaslug": perma, "image_input": image_ok.get(perma),
                "provider": e.get("provider_display_name") or e.get("provider_name"),
                "provider_slug": e.get("provider_slug"), "service_tier": e.get("service_tier"),
                "quantization": e.get("quantization"),
                "ttft_p50_s": s["p50_latency"] / 1000, "ttft_p90_s": (s.get("p90_latency") or 0) / 1000 or None,
                "throughput_p50_tok_s": s["p50_throughput"],
                "price_in_usd_per_1m": float(p.get("prompt") or 0) * 1e6,
                "price_out_usd_per_1m": float(p.get("completion") or 0) * 1e6,
                "is_byok_only": e.get("is_byok_only"), "is_free": e.get("is_free"),
            })
    dst = root / f"openrouter_{date_tag}.csv"
    with open(dst, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    n_models = len({o["aa_name"] for o in out})
    print(f"{len(out)} endpoints for {n_models} AA variants -> {dst}")
    print(f"{len(missing)} AA variants without an OpenRouter mapping")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
