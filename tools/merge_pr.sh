#!/usr/bin/env bash
# Merges a pull request (squash), but only if every check on it passed
# (issue #79). Merging is the push to production, so ask Anthony first.
#
# Usage: tools/merge_pr.sh <PR number> [--no-tests]
#   --no-tests  allow a PR whose files don't start the tests (data or docs only)
set -euo pipefail
n="${1:?PR number}"; allow_no_tests="${2:-}"
R=repos/spokanerising/spokane-in-progress

sha=$(gh api "$R/pulls/$n" -q .head.sha)
gh api "$R/commits/$sha/check-runs?per_page=100" > /tmp/checks-$n.json

ALLOW_NO_TESTS="$allow_no_tests" python3 - "$n" "$sha" /tmp/checks-$n.json <<'PY'
import json, os, sys
n, sha, path = sys.argv[1:]
runs = json.load(open(path))["check_runs"]
latest = {}
for r in sorted(runs, key=lambda r: r.get("started_at") or ""):
    latest[r["name"]] = r          # the newest run of each check
problems = []
for name, r in sorted(latest.items()):
    if r["status"] != "completed":
        problems.append(f"{name}: still running")
    elif r["conclusion"] not in ("success", "skipped", "neutral"):
        problems.append(f"{name}: {r['conclusion']}")
if "test" not in latest and os.environ.get("ALLOW_NO_TESTS") != "--no-tests":
    problems.append("the tests haven't run on this commit (use --no-tests only for data or docs PRs)")
print(f"PR #{n} at {sha[:7]}: " + ", ".join(f"{k} {v.get('conclusion') or v['status']}" for k, v in sorted(latest.items())))
if problems:
    print("Not merging:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
PY

gh api -X PUT "$R/pulls/$n/merge" -f merge_method=squash -f sha="$sha" -q '"Merged: \(.sha[0:7]) \(.message)"'
