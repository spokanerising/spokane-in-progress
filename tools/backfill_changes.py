"""Fill data/project-changes.json from the data refreshes in git history
(issue 164). Replays every committed projects.json on main, oldest first,
through changes.update(), dated by each commit's day (Pacific).

Run once from the repo root, with enough history:
    git fetch --depth=400 origin main
    python3 tools/backfill_changes.py origin/main
It starts the file over. The daily build carries on from there."""
import json, os, subprocess, sys
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import changes

ref = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
log = subprocess.run(["git", "log", "--first-parent", "--reverse", "--format=%H %cI", ref, "--", "projects.json"],
                     capture_output=True, text=True, check=True).stdout.split("\n")
try:
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/Los_Angeles")
except Exception:
    tz = None
if os.path.exists(changes.PATH):
    os.remove(changes.PATH)
n = 0
for line in filter(None, log):
    sha, when = line.split(" ", 1)
    day = datetime.fromisoformat(when).astimezone(tz).date().isoformat() if tz else when[:10]
    try:
        raw = subprocess.run(["git", "show", f"{sha}:projects.json"], capture_output=True, text=True, check=True).stdout
        data = json.loads(raw)
    except (subprocess.CalledProcessError, ValueError):
        continue
    projects = data.get("projects") if isinstance(data, dict) else data
    if not isinstance(projects, list):
        continue
    changes.update(projects, day=day)
    n += 1
data = changes.load()
print(f"Replayed {n} versions of projects.json since {data['since']}: "
      f"{sum(len(v) for v in data['events'].values())} lines for {len(data['events'])} projects.")
