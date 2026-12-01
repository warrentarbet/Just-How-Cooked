#!/usr/bin/env bash
set -euo pipefail

TAG="${1:?usage: build.sh TAG [base|cand|tree|dist]}"
KIND="${2:-tree}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
FLOW="$ROOT/.bench/flow"
INST="$FLOW/inst/$TAG"
STORE="$ROOT/data/engine/store"

case "$TAG" in *[!A-Za-z0-9._-]*|"") echo "bad tag" >&2; exit 2;; esac

worktree() {
  local dir="$1"
  if [ ! -e "$dir/.git" ]; then
    git -C "$ROOT" worktree add --detach "$dir" HEAD >/dev/null
  fi
  [ -e "$dir/node_modules" ] || ln -s "$ROOT/node_modules" "$dir/node_modules"
}

mkdir -p "$INST"
rm -rf "$INST/app"
mkdir -p "$INST/app"

case "$KIND" in
  base)
    SRC="$FLOW/base"
    worktree "$SRC"
    ;;
  cand)
    SRC="$FLOW/cand"
    worktree "$SRC"
    ;;
  tree)
    SRC="$FLOW/full"
    worktree "$SRC"
    git -C "$SRC" checkout --quiet --detach "$(git -C "$ROOT" rev-parse HEAD)"
    git -C "$SRC" checkout --quiet -- .
    git -C "$SRC" clean --quiet -fd -- src content public
    rsync -a --delete --exclude engine --exclude server/score.ts "$ROOT/src/" "$SRC/src/"
    git -C "$SRC" checkout --quiet -- src/engine src/server/score.ts
    rsync -a --delete "$ROOT/content/" "$SRC/content/"
    rsync -a --delete "$ROOT/public/" "$SRC/public/"
    cp "$ROOT/index.html" "$ROOT/vite.config.ts" "$SRC/"
    ;;
  dist)
    cp -r "$ROOT/dist/client" "$INST/app/client"
    cp -r "$ROOT/dist/server" "$INST/app/server"
    ;;
  *)
    echo "kind must be base, cand, tree or dist" >&2
    exit 2
    ;;
esac

if [ "$KIND" != "dist" ]; then
  (
    cd "$SRC"
    node node_modules/vite/bin/vite.js build --logLevel warn --outDir "$INST/app/client"
    node node_modules/vite/bin/vite.js build --logLevel warn --ssr src/server.ts --outDir "$INST/app/server"
  )
  git -C "$SRC" rev-parse HEAD > "$INST/commit"
  git -C "$SRC" status --short > "$INST/changes"
fi

DATA="$INST/data"
rm -rf "$DATA"
mkdir -p "$DATA/engine/store/live"
ln -s "$ROOT/data/dist" "$DATA/dist"
if [ -f "$STORE/CURRENT" ]; then
  ID="$(tr -d '[:space:]' < "$STORE/CURRENT")"
  case "$ID" in ref-[0-9a-f-]*) ;; *) echo "unexpected snapshot id" >&2; exit 3;; esac
  printf '%s\n' "$ID" > "$DATA/engine/store/CURRENT"
  ln -s "$STORE/$ID" "$DATA/engine/store/$ID"
fi

test ! -L "$INST/app/server/server.js"
test ! -L "$DATA/engine/store/live"
echo "$INST"
