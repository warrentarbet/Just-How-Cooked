#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
exec node --enable-source-maps --import ./scripts/engine/ts.mjs --test "$@" src/engine/test/*.test.ts
