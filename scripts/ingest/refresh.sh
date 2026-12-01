#!/usr/bin/env bash
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
STORE="$ROOT/data/engine/store"
MODE="all"
OFFLINE=0
FRESH=0
FORCE=""
TEST=0
OCC_DAILY="s40_machine s50_cost_test s06_spine"
ENT_DAILY="market companies hiring finish"

usage() {
  cat <<'TEXT'
usage: scripts/ingest/refresh.sh [all|daily|engine] [--offline] [--fresh] [--force] [--test]

  all      site index, every source and every staged table, then compile, gate and swap (default)
  daily    the sources that move within a week: model prices, capability measurements,
           layoff notices, filings and postings; then compile, gate and swap
  engine   no fetching and no staging: compile what is staged, gate and swap

  --offline  fetch nothing: restage the occupation tables from the cache and rebuild the
             entities manifest and checks only
  --fresh    download again every file the occupation stage has cached (wages, projections,
             O*NET and the other annual files are otherwise fetched once and kept)
  --force    publish even when the gate objects
  --test     run the engine test suite against the published set at the end
TEXT
}

for arg in "$@"; do
  case "$arg" in
    all|daily|engine) MODE="$arg" ;;
    --offline) OFFLINE=1 ;;
    --fresh) FRESH=1 ;;
    --force) FORCE="--force" ;;
    --test) TEST=1 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; exit 2 ;;
  esac
done

mkdir -p "$STORE"
exec 9> "$ROOT/data/engine/.refresh.lock"
if ! flock -n 9; then
  printf 'refresh: another refresh holds %s\n' "$ROOT/data/engine/.refresh.lock"
  exit 3
fi

STARTED="$(date -u +%s)"
BEFORE="$(cat "$STORE/CURRENT" 2>/dev/null || true)"

step() {
  printf '%s == %s\n' "$(date -u +%H:%M:%S)" "$1"
}

stop() {
  printf 'refresh: %s failed; %s stays published\n' "$1" "${BEFORE:-nothing}"
  exit 1
}

cd /tmp

if [ "$MODE" = all ]; then
  step "site index"
  OUT="$(nice -n 10 node "$ROOT/scripts/data/build.mjs" --quiet 2>&1)" || {
    printf '%s\n' "$OUT" | tail -n 5
    stop "site index"
  }
  printf '%s\n' "$OUT" | head -n 2 | sed 's/^/  /'
fi

if [ "$MODE" != engine ]; then
  step "occupation stage"
  if [ "$OFFLINE" = 1 ]; then export OCC_OFFLINE=1; fi
  if [ "$FRESH" = 1 ] && [ "$OFFLINE" = 0 ]; then export OCC_REFRESH=1; fi
  if [ "$MODE" = daily ]; then
    bash "$HERE/occ/refresh.sh" $OCC_DAILY || stop "occupation stage"
  else
    bash "$HERE/occ/refresh.sh" || stop "occupation stage"
  fi
  step "entities stage"
  if [ "$OFFLINE" = 1 ]; then
    bash "$HERE/ent/refresh.sh" finish || stop "entities stage"
  elif [ "$MODE" = daily ]; then
    bash "$HERE/ent/refresh.sh" $ENT_DAILY || stop "entities stage"
  else
    bash "$HERE/ent/refresh.sh" || stop "entities stage"
  fi
fi

step "compile, gate, publish"
nice -n 10 node "$ROOT/scripts/engine/gate.mjs" --quiet $FORCE
RC=$?
if [ "$RC" -ne 0 ]; then
  printf 'refresh: nothing published; %s stays live\n' "${BEFORE:-nothing}"
  exit "$RC"
fi
ID="$(cat "$STORE/CURRENT")"
nice -n 10 node "$ROOT/scripts/engine/sources_md.mjs" | sed 's/^/  /'

step "swap"
PORT="${PORT:-7470}"
LIVE=""
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  LIVE="$(curl -s -m 2 "http://127.0.0.1:$PORT/health" 2>/dev/null | sed -n 's/.*"snapshot":"\([^"]*\)".*/\1/p')"
  if [ "$LIVE" = "$ID" ]; then break; fi
  sleep 1
done
if [ "$LIVE" = "$ID" ]; then
  printf '  the service on port %s is serving %s\n' "$PORT" "$ID"
elif [ -n "$LIVE" ]; then
  printf '  the service on port %s still serves %s; it reads %s every two seconds, check its log\n' "$PORT" "$LIVE" "$STORE/CURRENT"
else
  printf '  no engine answered on port %s; %s loads at the next start\n' "$PORT" "$ID"
fi

if [ "$TEST" = 1 ]; then
  step "engine tests"
  nice -n 10 bash "$ROOT/scripts/engine/test.sh" 2>&1 | grep -E '^(not ok|# (tests|pass|fail))' || true
fi

USED="$(du -sm "$ROOT/data/sources" 2>/dev/null | cut -f1)"
if [ "${USED:-0}" -gt 4096 ]; then
  printf 'refresh: data/sources holds %s MB, over the 4 GB limit\n' "$USED"
fi
printf '%s done in %s s: %s -> %s, data/sources %s MB\n' "$(date -u +%H:%M:%S)" "$(( $(date -u +%s) - STARTED ))" "${BEFORE:-nothing}" "$ID" "${USED:-0}"
