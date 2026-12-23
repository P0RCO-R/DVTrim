#!/bin/bash
# Run cm_offline on the review inputs; logs under logs/run_*.log
set -u
BIN=/mnt/data/DV/extracted/cm_offline
INP=$PWD/inputs
OUT=$PWD/out
mkdir -p "$OUT"
run() {
  name=$1; xml=$2; inp=$3
  CUDA_VISIBLE_DEVICES="" "$BIN" -m "$xml" "$INP/$inp" "$OUT/$name.tif" \
    --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" \
    --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" \
    --targ 1 --disable-gpu --threads 1 > "logs/run_$name.log" 2>&1
  rc=$?
  echo "$name rc=$rc wrote=$(grep -c 'Wrote frame' logs/run_$name.log) err=$(grep -ci 'error\|fail' logs/run_$name.log) cm29=$(grep -c 'CM 2.9' logs/run_$name.log) targ=$(grep -c 'Target: 1' logs/run_$name.log) gpu=$(grep -c 'GPU: none' logs/run_$name.log)"
}
run rnneutral /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml rampnew.tif
run rnliftgamma "$INP/newliftgamma025.xml" rampnew.tif
run rngain "$INP/newgain025.xml" rampnew.tif
run colneutral /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml colorsnew.tif
run colfieldx /mnt/data/DV/work/cmtest/field_6.xml colorsnew.tif
# existing satcolors under field_6 (exposes the I_adj>1 clamp gap; output pure letters)
CUDA_VISIBLE_DEVICES="" "$BIN" -m /mnt/data/DV/work/cmtest/field_6.xml /mnt/data/DV/work/reverse_lut/satcolors.tif "$OUT/satfield.tif" \
  --source-format "rgb bt2020 pq u16 full 1920x1080 24fps" --output-format "rgb bt709 gamma_bt1886 u16 full 1920x1080 24fps" \
  --targ 1 --disable-gpu --threads 1 > logs/run_satfield.log 2>&1
