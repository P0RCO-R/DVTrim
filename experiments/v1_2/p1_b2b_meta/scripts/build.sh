#!/usr/bin/env bash
# P1-B2b build: offline metadata timeline/selection prototype + unit tests +
# corpus probe.  Links the P1-B2a bridge v2 staticlib (read-only reuse).
#
# Everything is written under work/v1_2/p1_b2b_meta/ (build/, out/).
# Does not touch DVTrim/, p1_bridge_v2/ or git.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BRIDGE=/mnt/data/DV/work/v1_2/p1_bridge_v2
LIB="$BRIDGE/build/libdvt_rpu_bridge.a"
if [ ! -f "$LIB" ]; then
  echo "missing $LIB (build P1-B2a first: bash $BRIDGE/scripts/build.sh)" >&2
  exit 1
fi

mkdir -p build out
CXX=${CXX:-g++}
CXXFLAGS=(-std=c++17 -O2 -ffp-contract=off -Wall -Wextra -I "$ROOT" -I "$ROOT/tools" -I "$BRIDGE")
LIBS=("$LIB" -lpthread -ldl -lm)

echo "[1/2] unit tests"
"$CXX" "${CXXFLAGS[@]}" offline_meta.cpp offline_rpu.cpp tests/test_offline_meta.cpp \
  "${LIBS[@]}" -o build/test_offline_meta

echo "[2/2] corpus probe"
"$CXX" "${CXXFLAGS[@]}" offline_meta.cpp offline_rpu.cpp tools/offline_meta_probe.cpp \
  "${LIBS[@]}" -o build/offline_meta_probe

echo "build done: build/test_offline_meta build/offline_meta_probe"
