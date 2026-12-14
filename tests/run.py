"""Runs every test file in this folder, several at a time, and reports each.
  python3 tests/run.py            all of them
  python3 tests/run.py filters    just the ones whose name contains "filters" (several names: all of them)
  python3 tests/run.py --live     the checks of today's data (test_real_data.py)
  python3 tests/run.py --quick    lint + the smoke test, ~30 seconds (issue 247)
  python3 tests/run.py --changed  lint + smoke + only the tests for files changed on
                                  this branch (tests/pick.py says why). Never instead
                                  of the full run: every pull request still runs it all.
  TEST_WORKERS=1 python3 tests/run.py   one at a time
  TEST_RETRY=0 python3 tests/run.py     no second try (see below)
  python3 tests/run.py --shard 2/4      the second of four even shares (GitHub runs
                                        all four on separate machines at once)

Each file works in its own temporary copy of the site, so they can run side
by side. The slowest start first, so the run ends sooner (issue #41: GitHub's
machines have 4 processors, and one at a time the suite took ~3 minutes).
The slowest files also run in halves, side by side (SPLIT, harness.part()).

A file that fails gets one more run on its own after the rest finish, when
the machine is quiet: side by side, a busy machine sometimes pushed a page
load past its time limit (Dec. 2026). It passes only if that run passes, and
it is still reported as flaky (a warning on the GitHub run), so a test that
keeps needing the second try gets looked at instead of hidden.
"""
import glob, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed

here = os.path.dirname(os.path.abspath(__file__))
# Tests of today's data (#79). The rest run on the frozen copy in fixtures/,
# so they fail only when code breaks. "--live" runs just these, on today's
# projects.json (the Tests workflow does, after each refresh).
LIVE = ["test_real_data.py"]
args = sys.argv[1:]
live = "--live" in args
quick = "--quick" in args
changed = "--changed" in args
shard = next((args[i + 1] for i, a in enumerate(args[:-1]) if a == "--shard"), "1/1")
args = [a for i, a in enumerate(args) if a not in ("--live", "--quick", "--changed", "--shard")
        and not (i and args[i - 1] == "--shard")]
if quick or changed:
    # Typos first: seconds, and they'd fail the slow tests anyway.
    if subprocess.run(["bash", os.path.join(os.path.dirname(here), "tools", "lint.sh")]).returncode:
        sys.exit(1)
picks = args or [""]   # names to match; several run all of them
if live:
    os.environ["SIP_LIVE_DATA"] = "1"
workers = int(os.environ.get("TEST_WORKERS") or min(4, os.cpu_count() or 1))
# Rough seconds per file on GitHub (Dec. 2026, four at a time), for starting the
# slowest first and for even shards. Out of date only costs a little speed;
# any file not listed counts as 5 s.
SECONDS = {"test_accessibility.py": 246, "test_inventory.py": 183, "test_phone_app.py": 119,
           "test_build_offline.py": 58, "test_polish.py": 58, "test_atlas_page.py": 56, "test_filters.py": 55,
           "test_map_layers.py": 51, "test_browsers.py": 36, "test_search.py": 32, "test_map_image.py": 32,
           "test_speed.py": 31, "test_editor.py": 31, "test_info_pages.py": 26, "test_pages.py": 24,
           "test_houses.py": 24, "test_keycard.py": 23, "test_smoke.py": 21, "test_stats_interactive.py": 19,
           "test_project_page.py": 18, "test_chart_images.py": 17, "test_share_download.py": 17,
           "test_proforma_engine.py": 16, "test_map_tools.py": 16, "test_chart_builder.py": 15,
           "test_dark_mode.py": 14, "test_offline.py": 13}
# Files that run in this many parts, side by side (each takes its share with harness.part()).
SPLIT = {"test_accessibility.py": 2, "test_inventory.py": 2}

paths = [p for p in sorted(glob.glob(os.path.join(here, "test_*.py"))) if any(k in os.path.basename(p) for k in picks)
         and (live == (os.path.basename(p) in LIVE) or args)]
if quick:
    paths = [os.path.join(here, "test_smoke.py")]
elif changed:
    sys.path.insert(0, here)
    import pick as picker   # tests/pick.py (not "picks", the name filter above)
    chosen, why = picker.pick(picker.changed_files())
    print("\n".join(why) or "No changed files.")
    if chosen != picker.ALL:   # today's-data checks stay with the refresh (--live)
        paths = [os.path.join(here, t) for t in sorted(chosen) if os.path.exists(os.path.join(here, t)) and t not in LIVE]
    print(f"Running {len(paths)} of {len(picker.tests())} test files.\n", flush=True)
# One job per file, or per part of a split file: (path, "k/n" or "").
jobs = [(p, f"{k}/{n}" if n > 1 else "") for p in paths for n in [SPLIT.get(os.path.basename(p), 1)] for k in range(1, n + 1)]
cost = lambda job: SECONDS.get(os.path.basename(job[0]), 5) / SPLIT.get(os.path.basename(job[0]), 1)
jobs.sort(key=cost, reverse=True)
mine, of = (int(x) for x in shard.split("/"))
if of > 1:
    # Even shares: each job, slowest first, goes to the share with the least so far.
    loads = [[0, []] for _ in range(of)]
    for job in jobs:
        least = min(loads, key=lambda x: x[0])
        least[0] += cost(job); least[1].append(job)
    jobs = loads[mine - 1][1]
    print(f"Shard {mine} of {of}: {len(jobs)} jobs, about {loads[mine - 1][0]:.0f}s of tests.", flush=True)
name = lambda job: os.path.basename(job[0]) + (f" {job[1]}" if job[1] else "")


def run(job):
    start = time.time()
    env = dict(os.environ, TEST_PART=job[1]) if job[1] else None
    result = subprocess.run([sys.executable, job[0]], capture_output=True, text=True, env=env)
    return job, result, time.time() - start


began = time.time()
failed = []
with ThreadPoolExecutor(max_workers=workers) as pool:
    for future in as_completed([pool.submit(run, j) for j in jobs]):
        job, result, took = future.result()
        last = (result.stdout.strip().splitlines() or [""])[-1]
        status = "ok  " if result.returncode == 0 else "FAIL"
        print(f"{status} {name(job):30s} {took:5.1f}s  {last}", flush=True)
        if result.returncode:
            failed.append((job, result))

retry = os.environ.get("TEST_RETRY", "1") != "0"
flaky = []
if retry and failed:
    print(f"\nTrying {len(failed)} failed file(s) again, one at a time:", flush=True)
    still = []
    for job, first in failed:
        _, result, took = run(job)
        last = (result.stdout.strip().splitlines() or [""])[-1]
        if result.returncode == 0:
            print(f"ok   {name(job):30s} {took:5.1f}s  passed on the second try (flaky)", flush=True)
            flaky.append((job, first))
        else:
            print(f"FAIL {name(job):30s} {took:5.1f}s  {last}", flush=True)
            still.append((job, result))
    failed = still

for job, first in flaky:
    # What went wrong the first time, for whoever looks into it.
    err = (first.stderr.strip().splitlines() or [""])[-1][:200]
    print(f"\n==== {name(job)} (flaky; first run failed)", first.stderr[-1500:], sep="\n")
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::warning title=Flaky test::{name(job)} failed, then passed on its own. First error: {err}")

for job, result in failed:
    print(f"\n==== {name(job)}", result.stdout[-2000:], result.stderr[-4000:], sep="\n")
note = f", {len(flaky)} on the second try" if flaky else ""
print(f"\n{len(jobs) - len(failed)} of {len(jobs)} files passed{note} in {time.time() - began:.0f}s ({workers} at a time).")
sys.exit(1 if failed else 0)
