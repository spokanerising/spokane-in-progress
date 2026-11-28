#!/usr/bin/env bash
# Quick checks that catch typo-level bugs in seconds, before the slow tests
# (issue #79). Run by the Tests workflow on every push of code.
#   - Python: ruff's pyflakes rules. Undefined names, unused variables, and an
#     import hidden by a loop variable (the Nov. 28 build crash, #76).
#   - JavaScript: eslint's no-undef. Every script parses, and every name it
#     uses exists (tools/eslint.config.mjs).
# Locally: pip install -r requirements-test.txt; npm install --no-save eslint@9.39.5 globals@15.15.0
set -euo pipefail
ruff check --select F --output-format concise .
npx --no-install eslint -c tools/eslint.config.mjs --no-warn-ignored ./*.js functions
echo "Lint passed."
