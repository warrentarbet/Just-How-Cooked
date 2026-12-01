#!/usr/bin/env bash
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
PY="$ROOT/.venv/bin/python"
LOG="$ROOT/data/sources/_logs"
mkdir -p "$LOG"
cd /tmp
STEPS="s01_soc s02_onet s03_oews s04_ep s05_bls_req s07_oflc s10_entry s11_scorecard s12_acs_pums s20_aei s21_measures s22_gdpval s30_exposure s40_machine s50_cost_test s60_premium s06_spine"
if [ "$#" -gt 0 ]; then STEPS="$*"; fi
for step in $STEPS; do
  printf '%s %s\n' "$(date -u +%H:%M:%S)" "$step"
  rc=0
  nice -n 10 "$PY" -I "$HERE/$step.py" > "$LOG/occ_$step.log" 2>&1 || rc=$?
  grep -c "^staged" "$LOG/occ_$step.log" | sed 's/^/  tables staged: /'
  if [ "$rc" -ne 0 ]; then
    tail -n 8 "$LOG/occ_$step.log"
    printf 'failed: %s (log: %s)\n' "$step" "$LOG/occ_$step.log"
    exit 1
  fi
done
nice -n 10 "$PY" -I "$HERE/check.py" --fix --quiet || exit 1
nice -n 10 "$PY" -I "$HERE/sources_md.py" || exit 1
