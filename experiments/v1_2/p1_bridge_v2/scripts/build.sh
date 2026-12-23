#!/usr/bin/env bash
# P1-B2a reproducible build: bridge v2 staticlib, C ABI harness, craft helper,
# crafted probe RPUs, comparisons and evidence tables.
#
# Everything is written under work/v1_2/p1_bridge_v2/ (target/ is a build
# artifact and is excluded from SHA256SUMS).  Does not touch DVTrim/.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
P1REV=/mnt/data/DV/work/v1_2/p1_design_review
mkdir -p build out/crafted

# 1) Rust bridge v2 (libdovi 3.3.2 from the local cargo cache, offline).
cargo build --offline --release --manifest-path rpu_bridge/Cargo.toml --target-dir "$ROOT/target"
# 2) Probe helper that writes RPUs dovi_tool cannot generate.
cargo build --offline --release --manifest-path tools/rpu_craft/Cargo.toml --target-dir "$ROOT/target"
# 3) C++ C-ABI caller, compiled against the cm_offline_rpu.hpp mirror and the
#    legacy cm29_rpu.hpp mirror (static_asserts on both layouts run here).
g++ -std=c++17 -O2 -Wall -Wextra -I "$ROOT" -I /mnt/data/DV/DVTrim/src \
    harness/bridge_v2_dump.cpp target/release/libdvt_rpu_bridge.a \
    -lpthread -ldl -lm -o build/bridge_v2_dump

# 4) Crafted probe RPUs (CRC-valid, written by libdovi 3.3.2).
./target/release/rpu_craft no-dm     "$P1REV/probe/rpu/rv_l8_only.rpu"      out/crafted/no_dm.rpu
./target/release/rpu_craft no-v40    "$P1REV/probe/rpu/rv_l2_allfields.rpu" out/crafted/no_v40.rpu
./target/release/rpu_craft compressed "$P1REV/probe/rpu/rv_l2_t28_l8_t1.rpu" out/crafted/compressed.rpu
python3 - "$P1REV" <<'PY'
import sys
p1 = sys.argv[1]
a = open(f"{p1}/probe/rpu/rv_shot2_l8_t28.rpu", "rb").read()
b = open("out/crafted/no_dm.rpu", "rb").read()
open("out/crafted/no_dm_tail.rpu", "wb").write(a + b)
PY

# 5) Compare against dovi_tool export JSON / block_order_summary.json, and
#    extract report tables.
python3 scripts/compare.py
python3 scripts/evidence.py > out/evidence_print.txt

echo "build+compare done: results_p1_bridge_v2.json, out/compare_detail.json, out/evidence_tables.json"
