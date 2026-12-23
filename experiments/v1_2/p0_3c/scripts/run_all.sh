#!/bin/bash
# Re-run the P0-3c validation suite (no cm_offline/GDB needed; uses saved captures).
set -e
cd /mnt/data/DV/work/v1_2/p0_3c_tone
python3 scripts/test_all_exact.py
python3 scripts/test_newcases.py
python3 scripts/test_review64.py
python3 scripts/parse_caps.py
python3 scripts/compare_color.py
python3 scripts/decompose.py
python3 scripts/compare_ramp_jit_if.py
python3 scripts/build_results.py > /dev/null
echo "results_p0_3c.json updated"
