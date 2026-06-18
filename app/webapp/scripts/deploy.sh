#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="$ROOT_DIR/dist"

DEPLOY_HOST="${DEPLOY_HOST:-deploy@115.190.199.42}"
DEPLOY_PATH="${DEPLOY_PATH:-/var/www/volly/webapp}"

BUILD_FIRST=1
DRY_RUN=0

usage() {
  cat <<EOF
Usage: $(basename "$0") [options]

Build the webapp and sync dist/ to the remote server via rsync.

Options:
  --dry-run      Show what would be uploaded without changing remote files
  --skip-build   Skip local build and upload the existing dist/ directory
  -h, --help     Show this help message

Environment variables:
  DEPLOY_HOST    Remote SSH target, default: $DEPLOY_HOST
  DEPLOY_PATH    Remote directory, default: $DEPLOY_PATH

Examples:
  npm run deploy
  npm run deploy -- --dry-run
  DEPLOY_HOST=deploy@example.com DEPLOY_PATH=/srv/webapp npm run deploy
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --skip-build)
      BUILD_FIRST=0
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      echo >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [[ $BUILD_FIRST -eq 1 ]]; then
  echo "==> Building webapp"
  npm run build --prefix "$ROOT_DIR"
fi

if [[ ! -d "$DIST_DIR" ]]; then
  echo "dist directory not found: $DIST_DIR" >&2
  exit 1
fi

if [[ $DRY_RUN -eq 1 ]]; then
  echo "==> Checking remote directory"
  ssh "$DEPLOY_HOST" "test -d '$DEPLOY_PATH'" || {
    echo "Remote directory does not exist: $DEPLOY_HOST:$DEPLOY_PATH" >&2
    echo "Run without --dry-run once, or create it manually first." >&2
    exit 1
  }
else
  echo "==> Ensuring remote directory exists"
  ssh "$DEPLOY_HOST" "mkdir -p '$DEPLOY_PATH'"
fi

RSYNC_ARGS=(
  -rlvz
  --delete
  --omit-dir-times
  --no-times
  --no-perms
  --no-owner
  --no-group
)
if [[ $DRY_RUN -eq 1 ]]; then
  RSYNC_ARGS+=(--dry-run)
fi

echo "==> Syncing $DIST_DIR/ -> $DEPLOY_HOST:$DEPLOY_PATH/"
rsync "${RSYNC_ARGS[@]}" "$DIST_DIR"/ "$DEPLOY_HOST:$DEPLOY_PATH/"

echo "==> Done"
