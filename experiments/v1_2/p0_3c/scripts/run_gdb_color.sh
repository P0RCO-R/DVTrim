#!/bin/bash
cd /mnt/data/DV/work/v1_2/p0_3c_tone
run() { # tag input xml
  P03C_INPUT=data/$2.tif P03C_XML=$3 P03C_OUTPUT=out/g_$1.tif P03C_CAP=logs/cap_$1.txt \
    timeout 180 gdb -q -batch -x gdb/capture_tone2.gdb /mnt/data/DV/extracted/cm_offline > logs/gdb_$1.log 2>&1
  echo "$1 exit=$? cap=$(wc -l < logs/cap_$1.txt 2>/dev/null)"
}
run colneutral dcolora /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml
run colchroma dcolora /mnt/data/DV/work/cmtest/field_6.xml
run coledge dcolora /mnt/data/DV/work/cmtest/field_7.xml
run colsatur dcolorb /mnt/data/DV/work/cmtest/neutral_cm29_v205.xml
run gammaneutral dneutral /mnt/data/DV/work/reverse_tone/t5.xml
run liftgamma dneutral /mnt/data/DV/work/cmtest/t_lift_gamma.xml
