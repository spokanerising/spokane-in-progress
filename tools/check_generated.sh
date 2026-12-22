#!/usr/bin/env bash
# Fails if a pull request changes files the data refresh writes (issue #79).
#
# Those files (projects.json, the city records, the build notes, the pages in
# p/, n/, d/, by/ and projects/, _redirects, and so on) are rebuilt on main after every merge. A PR's
# copy is built from older data, so merging it can briefly put old data back
# on the live site, and it collides with the refresh that's saving at the
# same moment. Code that changes what the build writes is fine: the refresh
# runs again whenever build code merges.
#
# Usage: tools/check_generated.sh [--list] BASE HEAD   (needs full history)
#        --list prints just the files, one per line, and never fails
# Fix:   tools/drop_generated.sh, then commit and push.
set -euo pipefail
list=""; [ "${1:-}" = "--list" ] && { list=1; shift; }
base="${1:?base commit}"; head="${2:?head commit}"
from=$(git merge-base "$base" "$head")

changed=$(git diff --name-only "$from" "$head" | sort -u)
# Every file a "Refresh project data" commit on main has written lately,
# plus the outputs the refresh always owns.
written=$(git log "$base" --since="90 days ago" --grep='^Refresh project data$' --format= --name-only | sort -u)
owned='^(projects\.json|projects\.csv|houses\.json|sitemap\.xml|og-card\.png|boundaries\.geojson|(p|n|d|by|projects|cards|wrapped|month|open-data)/|_redirects|data/month(s|-reports)?\.json|data/news-(index|matches|candidates|archive)\.json|data/capacity/|data/building-heights\.json|data/roofs/|data/rates\.json|data/rates-history\.json|data/market\.json|data/uw-rents\.json|data/sales\.json|data/sales-history\.json|data/buyers\.json|data/home-sizes\.json|data/evidence\.json|data/performance\.json|data/performance-parcels\.json|data/performance-places\.json|data/performance-pick\.json|data/performance-lots\.json|data/charges\.json|data/costs\.json|data/final-dates\.json)'

hits=$( { comm -12 <(printf '%s\n' "$changed") <(printf '%s\n' "$written"); printf '%s\n' "$changed" | grep -E "$owned"; } | grep -v '^$' | sort -u || true)

if [ -n "$list" ]; then
  [ -n "$hits" ] && printf '%s\n' "$hits"
  exit 0
fi
if [ -z "$hits" ]; then
  echo "No generated files in this pull request."
  exit 0
fi
count=$(printf '%s\n' "$hits" | wc -l)
echo "::error::This pull request changes $count file(s) the data refresh writes. Run tools/drop_generated.sh, commit and push. The refresh rebuilds them on main after the merge."
printf '%s\n' "$hits" | head -40
[ "$count" -gt 40 ] && echo "… and $((count - 40)) more"
exit 1
