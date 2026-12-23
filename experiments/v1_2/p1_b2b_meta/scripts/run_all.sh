#!/usr/bin/env bash
# P1-B2b full run: build -> inputs -> unit tests -> 1.1.0 parity -> corpus/cmlog/
# timeline comparison -> results_p1_b2b_meta.json.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

bash scripts/build.sh
python3 scripts/make_inputs.py
./build/test_offline_meta > out/unit_results.json
python3 scripts/check_v110_error_parity.py
python3 scripts/compare_corpus.py
