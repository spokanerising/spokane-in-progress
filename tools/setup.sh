#!/usr/bin/env bash
# One command to make a fresh machine (or a Claude session) ready to build,
# lint and test the site (issue 247, A4). Same versions as GitHub's runs.
#   bash tools/setup.sh          Python packages, Chromium, eslint
#   bash tools/setup.sh --all    also WebKit and Firefox (test_browsers.py) and poppler (pdf_thumbs.py)
set -euo pipefail
cd "$(dirname "$0")/.."
PIP="pip install --quiet"
$PIP -r requirements-test.txt 2>/dev/null || $PIP --break-system-packages -r requirements-test.txt
if [ "${1:-}" = "--all" ]; then
  python3 -m playwright install --with-deps chromium webkit firefox
  command -v pdftoppm >/dev/null || sudo apt-get install -y --no-install-recommends poppler-utils
else
  python3 -m playwright install chromium
fi
npm install --silent --no-save --no-package-lock eslint@9.39.5 globals@15.15.0
echo "Ready. Try: bash tools/lint.sh && python3 tests/run.py --quick"
