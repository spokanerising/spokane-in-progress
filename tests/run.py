"""Runs every test file in this folder, several at a time, and reports each.
  python3 tests/run.py            all of them
  python3 tests/run.py filters    just the ones whose name contains "filters"
  python3 tests/run.py --live     the checks of today's data (test_real_data.py)
  python3 tests/run.py --quick    lint + the smoke test, ~30 seconds (issue 247)
  python3 tests/run.py --changed  lint + smoke + only the tests for files changed on
                                  this branch (tests/pick.py says why). Never instead
                                  of the full run: every pull request still runs it all.
  TEST_WORKERS=1 python3 tests/run.py   one at a time
  TEST_RETRY=0 python3 tests/run.py     no second try (see below)

Each file works in its own temporary copy of the site, so they can run side
by side. The slowest start first, so the run ends sooner (issue #41: GitHub's
machines have 4 processors, and one at a time the suite took ~3 minutes).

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
args = [a for a in args if a not in ("--live", "--quick", "--changed")]
if quick or changed:
    # Typos first: seconds, and they'd fail the slow tests anyway.
    if subprocess.run(["bash", os.path.join(os.path.dirname(here), "tools", "lint.sh")]).returncode:
        sys.exit(1)
pick = args[0] if args else ""
if live:
    os.environ["SIP_LIVE_DATA"] = "1"
workers = int(os.environ.get("TEST_WORKERS") or min(4, os.cpu_count() or 1))
SLOW_FIRST = ["test_accessibility.py", "test_filters.py", "test_map_image.py", "test_info_pages.py",
              "test_editor.py", "test_share_download.py", "test_map_tools.py", "test_chart_images.py"]

paths = [p for p in sorted(glob.glob(os.path.join(here, "test_*.py"))) if pick in os.path.basename(p)
         and (live == (os.path.basename(p) in LIVE) or pick)]
if quick:
    paths = [os.path.join(here, "test_smoke.py")]
elif changed:
    sys.path.insert(0, here)
    import pick as picker   # "pick" above is the name filter
    chosen, why = picker.pick(picker.changed_files())
    print("\n".join(why) or "No changed files.")
    if chosen != picker.ALL:   # today's-data checks stay with the refresh (--live)
        paths = [os.path.join(here, t) for t in sorted(chosen) if os.path.exists(os.path.join(here, t)) and t not in LIVE]
    print(f"Running {len(paths)} of {len(picker.tests())} test files.\n", flush=True)
paths.sort(key=lambda p: SLOW_FIRST.index(os.path.basename(p)) if os.path.basename(p) in SLOW_FIRST else len(SLOW_FIRST))


def run(path):
    start = time.time()
    result = subprocess.run([sys.executable, path], capture_output=True, text=True)
    return path, result, time.time() - start


began = time.time()
failed = []
with ThreadPoolExecutor(max_workers=workers) as pool:
    for future in as_completed([pool.submit(run, p) for p in paths]):
        path, result, took = future.result()
        last = (result.stdout.strip().splitlines() or [""])[-1]
        status = "ok  " if result.returncode == 0 else "FAIL"
        print(f"{status} {os.path.basename(path):26s} {took:5.1f}s  {last}", flush=True)
        if result.returncode:
            failed.append((path, result))

retry = os.environ.get("TEST_RETRY", "1") != "0"
flaky = []
if retry and failed:
    print(f"\nTrying {len(failed)} failed file(s) again, one at a time:", flush=True)
    still = []
    for path, first in failed:
        _, result, took = run(path)
        last = (result.stdout.strip().splitlines() or [""])[-1]
        if result.returncode == 0:
            print(f"ok   {os.path.basename(path):26s} {took:5.1f}s  passed on the second try (flaky)", flush=True)
            flaky.append((path, first))
        else:
            print(f"FAIL {os.path.basename(path):26s} {took:5.1f}s  {last}", flush=True)
            still.append((path, result))
    failed = still

for path, first in flaky:
    # What went wrong the first time, for whoever looks into it.
    err = (first.stderr.strip().splitlines() or [""])[-1][:200]
    print(f"\n==== {os.path.basename(path)} (flaky; first run failed)", first.stderr[-1500:], sep="\n")
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::warning title=Flaky test::{os.path.basename(path)} failed, then passed on its own. First error: {err}")

for path, result in failed:
    print(f"\n==== {os.path.basename(path)}", result.stdout[-2000:], result.stderr[-4000:], sep="\n")
note = f", {len(flaky)} on the second try" if flaky else ""
print(f"\n{len(paths) - len(failed)} of {len(paths)} files passed{note} in {time.time() - began:.0f}s ({workers} at a time).")
sys.exit(1 if failed else 0)
