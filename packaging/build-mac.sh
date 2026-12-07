#!/bin/sh
# Build "dist/Joulescope Studio.app". Needs uv and npm.
set -eu
cd "$(dirname "$0")/.."

(cd frontend && npm ci && npm run build)
uv run --group desktop pyinstaller packaging/joulescope-studio.spec \
  --noconfirm --distpath dist --workpath build
echo "Built: dist/Joulescope Studio.app"
