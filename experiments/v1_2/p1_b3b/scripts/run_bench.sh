#!/bin/bash
# Build the P1-B3b offline benchmark with the production per-TU flags.
# Usage: run_bench.sh [output-binary]
set -euo pipefail
ROOT=/mnt/data/DV
B=$ROOT/work/v1_2/p1_b3b
GEN=$B/build/generated
SRC=$ROOT/DVTrim/src
OBJ=$B/bench/obj
OUT=${1:-$B/bench/bench_offline}
CXX=${CXX:-g++}
mkdir -p "$OBJ"

# Same flags as CMakeLists.txt for the offline scalar translation units.
SCALAR_FLAGS="-O3 -DNDEBUG -mavx2 -mfma -mno-avx512f -fno-fast-math -ffp-contract=off -fPIC"
# Same flags as the source properties of cm_offline_avx2.cpp.
AVX2_FLAGS="-O3 -DNDEBUG -mavx2 -mfma -mf16c -mno-avx512f -fno-fast-math -ffp-contract=off -fPIC"
# Same flags as dvtrim_offline_data (O2, strict FP).
DATA_FLAGS="-O2 -DNDEBUG -fno-fast-math -ffp-contract=off -fPIC"
# The benchmark harness itself (no FP math of its own).
BENCH_FLAGS="-O2 -DNDEBUG -mavx2 -mfma -mno-avx512f -fno-fast-math -ffp-contract=off"

for f in cm_offline_frame cm_offline_kernels cm_offline_lut cm_offline_params; do
  $CXX -std=c++20 $SCALAR_FLAGS -I"$SRC" -I"$GEN" -c "$SRC/$f.cpp" -o "$OBJ/$f.o"
done
$CXX -std=c++20 $AVX2_FLAGS -I"$SRC" -I"$GEN" -c "$SRC/cm_offline_avx2.cpp" -o "$OBJ/cm_offline_avx2.o"
$CXX -std=c++20 $DATA_FLAGS -I"$SRC" -I"$GEN" -c "$GEN/cm_offline_data.cpp" -o "$OBJ/cm_offline_data.o"
$CXX -std=c++20 $BENCH_FLAGS -I"$SRC" -I"$GEN" -c "$B/bench/bench_offline.cpp" -o "$OBJ/bench_offline.o"

$CXX -O3 -mavx2 -mfma -o "$OUT" "$OBJ"/*.o -lm
echo "built $OUT"
