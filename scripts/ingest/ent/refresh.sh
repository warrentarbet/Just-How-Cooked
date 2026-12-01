#!/usr/bin/env bash
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
LOG="$ROOT/data/sources/_logs"
mkdir -p "$LOG"
cd /tmp
GROUPS_ALL="filings titles market place degrees companies hiring roles finish"
GROUPS_RUN="${*:-$GROUPS_ALL}"

run() {
  local name="$1"
  shift
  printf '%s %s\n' "$(date -u +%H:%M:%S)" "$name"
  local rc=0
  nice -n 10 "$@" > "$LOG/ent_$name.log" 2>&1 || rc=$?
  tail -n 1 "$LOG/ent_$name.log" | cut -c1-240 | sed 's/^/  /'
  if [ "$rc" -ne 0 ]; then
    tail -n 12 "$LOG/ent_$name.log"
    printf 'failed: %s (log: %s)\n' "$name" "$LOG/ent_$name.log"
    exit 1
  fi
}

py() {
  local name="$1"
  local script="$2"
  shift 2
  run "$name" python3 -I "$HERE/$script" "$@"
}

for group in $GROUPS_RUN; do
  case "$group" in
    filings)
      py oflc_fetch oflc_fetch.py
      py oflc_build oflc_build.py
      ;;
    titles)
      py titles_fetch titles_fetch.py
      py titles_eval titles_build.py eval reuse
      py titles_build titles_build.py
      ;;
    market)
      py market_fetch market_fetch.py
      py market_btos market_btos.py
      py market_indeed market_indeed.py
      py market_bls market_bls.py
      py market_challenger market_challenger.py
      py market_sectors market_sectors.py
      py market_signals market_signals.py
      py warn_build warn_build.py
      ;;
    degrees)
      run degrees_programs node "$HERE/degrees_programs.mjs"
      py degrees_fit degrees_fit.py
      ;;
    companies)
      py companies_lca companies_lca.py
      py companies_edgar companies_edgar.py
      py companies_wikidata companies_wikidata.py
      py companies_identity companies_identity.py
      py companies_pay companies_pay.py
      py companies_warn companies_warn.py
      ;;
    place)
      py employers_fetch employers_fetch.py
      py place_build place_build.py
      py employers_build employers_build.py
      ;;
    hiring)
      py ats_tokens ats_tokens.py
      py ats_build ats_build.py
      py companies_entry companies_entry.py
      ;;
    roles)
      py roles_map roles_map.py
      py titles_vectors titles_vectors.py
      py titles_heldout titles_heldout.py
      py titles_spotcheck titles_spotcheck.py
      ;;
    finish)
      py build_manifest build_manifest.py
      py check check.py
      py sources_md sources_md.py
      ;;
    *)
      printf 'unknown group: %s (known: %s)\n' "$group" "$GROUPS_ALL"
      exit 2
      ;;
  esac
done
printf '%s done\n' "$(date -u +%H:%M:%S)"
