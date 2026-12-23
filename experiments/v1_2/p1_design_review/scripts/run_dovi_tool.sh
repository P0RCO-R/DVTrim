#!/bin/bash
# Run dovi_tool 2.3.4 generate+export for every review XML case.
# Writes probe/rpu/<case>.rpu, probe/json/<case>.json, probe/logs/<case>.log
# and prints a compact summary.  Only touches p1_design_review/.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
XML="$ROOT/probe/xml"
RPU="$ROOT/probe/rpu"
JSON="$ROOT/probe/json"
LOG="$ROOT/probe/logs"
mkdir -p "$RPU" "$JSON" "$LOG"
rc=0
for f in "$XML"/*.xml; do
  name="$(basename "$f" .xml)"
  log="$LOG/$name.log"
  {
    echo "== dovi_tool generate -x $f -o $RPU/$name.rpu"
    dovi_tool generate -x "$f" -o "$RPU/$name.rpu" 2>&1
    echo "generate_exit=$?"
  } > "$log"
  if [ -f "$RPU/$name.rpu" ]; then
    {
      # dovi_tool 2.3.4 writes the export file literally named "json=<name>"
      # (relative to cwd), so run inside the json dir and rename afterwards.
      echo "== (cd $JSON && dovi_tool export -d all=json=$name.json $RPU/$name.rpu)"
      ( cd "$JSON" && dovi_tool export -d "all=json=$name.json" "$RPU/$name.rpu" 2>&1 )
      echo "export_exit=$?"
      if [ -f "$JSON/json=$name.json" ]; then mv "$JSON/json=$name.json" "$JSON/$name.json"; fi
    } >> "$log"
  fi
  echo "### $name"
  grep -E 'generate_exit|export_exit|Error|error|at most|Invalid' "$log" | sed 's/^/  /'
done
exit $rc
