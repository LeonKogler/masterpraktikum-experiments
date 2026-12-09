#!/usr/bin/env bash
# Download the Artificial Analysis model leaderboard page. Its embedded data holds,
# per model variant: MMMU-Pro score, input/output price per 1M tokens, output speed,
# time to first token and time to first answer token.
#
# Run from the repository root:
#   bash E0/scripts/fetch_aa.sh
# Then extract the table:
#   python3 -I E0/scripts/extract_aa.py E0/data/raw/aa_leaderboard_models_<date>.html E0/data/aa_models_<date>.csv
#
# Data: Artificial Analysis (https://artificialanalysis.ai), cite with the download date.
set -euo pipefail
date_tag=$(date +%F)
out="E0/data/raw/aa_leaderboard_models_${date_tag}.html"
curl -sSL -A "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36" \
  -o "$out" "https://artificialanalysis.ai/leaderboards/models"
echo "saved $out ($(wc -c < "$out") bytes)"
