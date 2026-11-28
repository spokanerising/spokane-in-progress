#!/usr/bin/env bash
# Puts the data refresh's files back the way main has them, so a pull request
# carries only code (issue #79). Run on your branch, then commit and push.
#
# Usage: tools/drop_generated.sh [BASE]   (BASE defaults to origin/main)
set -euo pipefail
base="${1:-origin/main}"
git fetch --quiet origin main || true

hits=$(bash tools/check_generated.sh --list "$base" HEAD)
[ -z "$hits" ] && { echo "Nothing to drop."; exit 0; }

while IFS= read -r f; do
  if git cat-file -e "$base:$f" 2>/dev/null; then
    git checkout --quiet "$base" -- "$f"      # main's copy
  else
    git rm --quiet --cached -- "$f" && rm -f -- "$f"   # new on this branch only
  fi
done <<< "$hits"
echo "Put $(printf '%s\n' "$hits" | wc -l) generated file(s) back to $base. Commit and push."
