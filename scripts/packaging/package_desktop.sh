#!/usr/bin/env bash
# 功能：基于已生成的 backend staging 调用 Electron Builder 构建当前平台桌面发行包。 # nosemgrep
# Purpose: Build the current-platform desktop distribution with Electron Builder from an existing backend staging directory.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT/packages/desktop"

pnpm install --no-frozen-lockfile

pnpm run dist

echo "Desktop artifacts: $ROOT/build/package/artifacts/desktop"
