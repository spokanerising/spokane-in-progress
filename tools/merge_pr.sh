#!/usr/bin/env bash
# Merges a pull request (squash), but only if every check on it passed
# (issue #79). Merging is the push to production, so ask Anthony first.
#
# The tests skip data-only commits (tools/drop_generated.sh makes one), so if
# the newest commit has no test run, the tests of the newest commit that has
# one count, as long as everything since then is data only.
#
# Usage: tools/merge_pr.sh <PR number> [--no-tests]
#   --no-tests  allow a PR whose files never start the tests (data or docs only)
set -euo pipefail
n="${1:?PR number}"
export ALLOW_NO_TESTS="${2:-}"

python3 - "$n" <<'PY'
import json, os, re, subprocess, sys
R = "repos/spokanerising/spokane-in-progress"
n = sys.argv[1]

def api(path, *args):
    return json.loads(subprocess.run(["gh", "api", f"{R}/{path}", *args], check=True, capture_output=True, text=True).stdout)

def checks(sha):
    latest = {}
    for r in sorted(api(f"commits/{sha}/check-runs?per_page=100")["check_runs"], key=lambda r: r.get("started_at") or ""):
        latest[r["name"]] = r                      # the newest run of each check
    return latest

def state(r):
    return r["conclusion"] if r["status"] == "completed" else r["status"]

OK = ("success", "skipped", "neutral")
tested_by = lambda runs: any(k == "test" or k.startswith("test (") for k in runs)   # "test (1)" etc. with the repeat option
# Same list as paths-ignore in .github/workflows/tests.yml.
DATA_ONLY = re.compile(r"^(data/|permit-reports/|p/|n/|d/|by/)|^(projects\.json|boundaries\.geojson|sitemap\.xml|og-card\.png)$|\.md$")

pr = api(f"pulls/{n}")
head = pr["head"]["sha"]
latest = checks(head)
problems = [f"{k}: {state(r)}" for k, r in sorted(latest.items()) if state(r) not in OK]
print(f"PR #{n} at {head[:7]}: " + (", ".join(f"{k} {state(r)}" for k, r in sorted(latest.items())) or "no checks"))

if not tested_by(latest) and os.environ.get("ALLOW_NO_TESTS") != "--no-tests":
    commits = [c["sha"] for c in api(f"pulls/{n}/commits?per_page=100")][::-1]   # newest first
    tested = next((s for s in commits[1:] if tested_by(checks(s))), None)
    if not tested:
        problems.append("the tests haven't run on this pull request (--no-tests is only for data or docs PRs)")
    else:
        then = checks(tested)
        files = [f["filename"] for f in api(f"compare/{tested}...{head}")["files"]]
        code = [f for f in files if not DATA_ONLY.search(f)]
        print(f"  tests last ran on {tested[:7]}: " + ", ".join(f"{k} {state(r)}" for k, r in sorted(then.items()))
              + f"; since then {len(files)} file(s) changed, {len(code)} of them code")
        problems += [f"{k} on {tested[:7]}: {state(r)}" for k, r in sorted(then.items()) if state(r) not in OK]
        if code:
            problems.append("code changed after the last test run: " + ", ".join(code[:5]))

if problems:
    print("Not merging:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
out = api(f"pulls/{n}/merge", "-X", "PUT", "-f", "merge_method=squash", "-f", f"sha={head}")
print(f"Merged: {out['sha'][:7]} {out['message']}")
PY
