#!/bin/bash
set -u
cd "$(dirname "$0")/.."
GDB=/usr/bin/gdb; BIN=/mnt/data/DV/extracted/cm_offline
run() {
  cap=$1; inp=$2; xml=$3
  safe=$(echo "$cap" | tr "0-9" "abcdefghij")
  P03CR_XML="$xml" P03CR_INPUT="$PWD/inputs/$inp.tif" P03CR_OUTPUT="$PWD/out/g_$safe.tif" \
    P03CR_CAP="$PWD/data/cap_$cap.json" timeout 300 $GDB -q -batch -x gdb/capture_both.gdb "$BIN" \
    > "logs/gdb_$cap.log" 2>&1
  rc=$?
  n=$(python3 -c "import json;d=json.load(open('data/cap_$cap.json'));print(len(d['points']))" 2>/dev/null || echo 0)
  echo "$cap rc=$rc points=$n llvm=$(grep -c 'LLVM ERROR' logs/gdb_$cap.log) sig=$(grep -c 'SIG' logs/gdb_$cap.log)"
}
NEU=/mnt/data/DV/work/cmtest/neutral_cm29_v205.xml
F6=/mnt/data/DV/work/cmtest/field_6.xml
LG="$PWD/inputs/newliftgamma025.xml"
GA="$PWD/inputs/newgain025.xml"
GM="$PWD/inputs/newgamma025.xml"
run caa caa $NEU
run cdd cdd $NEU
run cee cee $NEU
run cgg cgg $NEU
run cii cii $NEU
run cnn_f6 cnn $F6
run coo_f6 coo $F6
run ckk ckk $NEU
run ckk_f6 ckk $F6
run caa_lg caa "$LG"
run caa_gain caa "$GA"
run caa_gamma caa "$GM"
