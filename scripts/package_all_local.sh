#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

bash scripts/check.sh
pnpm --dir packages/gui build
python scripts/package_backend.py --skip-gui-build
bash scripts/debug_packaged_app.sh --staging-dir .nonpublic/build/package/backend-staging
bash scripts/package_desktop.sh

echo "Backend staging: $ROOT/.nonpublic/build/package/backend-staging"
echo "Desktop artifacts: $ROOT/build/package/artifacts/desktop"
