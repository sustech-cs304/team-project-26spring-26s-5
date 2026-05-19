#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/packages/desktop"

pnpm install --no-frozen-lockfile

pnpm run dist

echo "Desktop artifacts: $ROOT/build/package/artifacts/desktop"
