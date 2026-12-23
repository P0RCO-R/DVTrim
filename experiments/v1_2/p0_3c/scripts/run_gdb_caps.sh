#!/bin/bash
cd /mnt/data/DV/work/v1_2/p0_3c_tone
declare -A M=( [ca]=2700 [cb]=30360 [cc]=32580 [cd]=35040 [ce]=39780 [cf]=41100 [cg]=48120 [ch]=6000 [ci]=30000 [cj]=50000 )
for k in ca cb cc cd ce cf cg ch ci cj; do
  P03C_INPUT=data/$k.tif P03C_OUTPUT=out/g_$k.tif P03C_CAP=logs/cap_${M[$k]}.txt \
    timeout 180 gdb -q -batch -x gdb/capture_tone.gdb /mnt/data/DV/extracted/cm_offline > logs/gdb_${M[$k]}.log 2>&1
  echo "$k ${M[$k]} exit=$? cap=$(wc -l < logs/cap_${M[$k]}.txt 2>/dev/null)"
done
