#!/bin/bash
# Reproduce the cm_offline (6.0.0-alpha1) order/target probes used by the
# P1-A review.  Output names are letters-only because cm_offline rewrites the
# last numeric run in the output filename.
# Read-only inputs: official cm_offline binary + P0-1b 64x64 RGB16 TIFF.
# Writes only under work/v1_2/p1_design_review/probe/{cmout,cmlogs}.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CM=/mnt/data/DV/extracted/cm_offline
IN=/mnt/data/DV/work/v1_2/p0_1b_review/input/small.tif
mkdir -p "$ROOT/probe/cmout" "$ROOT/probe/cmlogs"
run() { # outname xmlname
  timeout 240 "$CM" -m "$ROOT/probe/xml/$2.xml" "$IN" "$ROOT/probe/cmout/$1.tif" \
    --source-format "rgb bt2020 pq u16 full 64x64 24fps" \
    --output-format "rgb bt709 gamma_bt1886 u16 full 64x64 24fps" \
    --targ 1 --disable-gpu --disable-validation \
    > "$ROOT/probe/cmlogs/$1.log" 2>&1
  echo "$1 exit=$?"
}
# L8: XML document order / shot+frame / non-{1,28,49} TIDs
run eightonefirst                  rv_l8_order_t1_t28 &
run eighttwentyeightfirst          rv_l8_order_t28_t1 &
run eightshottwentyeightframeone   rv_l8_shot_t28_frame_t1 &
run eightfortytwoonly              rv_l8_tid42 &
run eightfortytwothenone           rv_l8_t42_then_t1 &
run eightonethenfortytwo           rv_l8_t1_then_t42 &
run eightsixteenonly               rv_l8_t16_only &
run eightsixteenthenone            rv_l8_t16_t1 &
run eighttwentysevenonly           rv_l8_t27_only &
run eightfortyeightonly            rv_l8_t48_only &
run eightthirtysevenonly           rv_l8_t37_only &
wait
# L2: target selection / non-{1,28,49} targets
run twofortytwoonly                rv_l2_t42_only &
run twofortytwothentwentyeight     rv_l2_t42_t28 &
run twotwentyeightthenfortytwo     rv_l2_t28_t42 &
run twofortytwothenfortynine       rv_l2_t42_t49 &
run twofortyninethenfortytwo       rv_l2_t49_t42 &
run twosixteenonly                 rv_l2_t16_only &
run twosixteenthenone              rv_l2_t16_t1 &
run twoonethensixteen              rv_l2_t1_t16 &
wait
run twosixteenzero                 rv_l2_t16_zero &
run twofortytwozero                rv_l2_t42_zero &
run twosixteenthenfortytwo         rv_l2_t16_t42 &
run twofortytwothensixteen         rv_l2_t42_t16 &
run twosixteenthtwentyeight        rv_l2_t16_t28 &
run twofortytwothenone             rv_l2_t42_t1 &
run twothirtysevenonly             rv_l2_t37_only &
run twothirtyseventhtwentyeight    rv_l2_t37_t28 &
run twofortytwowitheightone        rv_l2_t42_l8_t1 &
run twofortytwowitheightoneswapped rv_l2_t42_l8_t1_swapped &
run twoliftfourwithoutlfive        rv_l2_lift04_nol5 &
run twoliftfourwithlfive           rv_l2_lift04_l5 &
wait
