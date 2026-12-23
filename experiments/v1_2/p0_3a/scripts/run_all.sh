#!/bin/bash
# Reproduce P0-3a: capture kernel A pre-tone IPT, trace LUT2, verify exact model.
set -e
cd /mnt/data/DV/work/v1_2/p0_3a_input
ROOT=/mnt/data/DV
XML=$ROOT/work/cmtest/neutral_cm29_v205.xml
SRC='rgb bt2020 pq u16 full 64x64 24fps'
OUT='rgb bt709 gamma_bt1886 u16 full 64x64 24fps'
# 1. input
python3 scripts/gen_input.py
# 2. plain run
$ROOT/extracted/cm_offline -m $XML inputs/cases.tif out/cases_out.tif \
  --source-format "$SRC" --output-format "$OUT" --targ 1 --disable-gpu > logs/run_plain.log 2>&1
# 3. GDB capture of A output at B entry (rsi=0)
gdb -batch -x gdb/capture_a.gdb $ROOT/extracted/cm_offline > logs/capture_a.log 2>&1
# 4. LUT2 / nonlinearity traces
gdb -batch -x gdb/trace_corr.gdb $ROOT/extracted/cm_offline > logs/trace_corr.log 2>&1
gdb -batch -x gdb/trace_m.gdb    $ROOT/extracted/cm_offline > logs/trace_m.log 2>&1
gdb -batch -x gdb/trace_nl.gdb   $ROOT/extracted/cm_offline > logs/trace_nl.log 2>&1
# 5. verify + results
python3 input_exact.py
python3 scripts/verify_trace.py
python3 scripts/attribution.py
python3 scripts/e2e_check2.py
python3 scripts/make_results.py
