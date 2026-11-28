"""The whole build, run before every merge (issue #79).

- `build.py --offline` on a copy of the repo: no outside requests, as on a day
  every city server is down. It must finish, publish about as many projects as
  the last build, and pass its own publish check. Both build crashes of
  Nov. 27-28 would have failed here.
- A side step that crashes doesn't stop the build: its fields carry over from
  the last build, and a build note says so.
- The publish check holds back a build that lost projects or broke the data.
- net.py tries a busy server again, gives up on one that's down, and refuses
  everything offline.
"""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading, urllib.error, urllib.request
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1


def copy_repo():
    """A scratch copy of the repo's files (not .git), to build in."""
    dest = tempfile.mkdtemp(prefix="sip-build-")
    try:
        files = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, check=True, capture_output=True).stdout.decode().split("\0")
        # Files changed but not yet committed count too.
        files += [f for f in os.listdir(REPO) if f.endswith(".py")]
    except Exception:
        files = None
    if files is None:
        shutil.copytree(REPO, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "__pycache__", ".shots", ".vendor"))
        return dest
    for f in set(filter(None, files)):
        src = os.path.join(REPO, f)
        if os.path.isfile(src):
            os.makedirs(os.path.dirname(os.path.join(dest, f)) or dest, exist_ok=True)
            shutil.copy2(src, os.path.join(dest, f))
    return dest


before = json.load(open(os.path.join(REPO, "projects.json")))["projects"]

# ---- 1. The whole build, offline
site = copy_repo()
run = subprocess.run([sys.executable, "build.py", "--offline"], cwd=site, capture_output=True, text=True, timeout=600)
log = run.stdout + run.stderr
check(run.returncode == 0, f"the offline build finished (exit {run.returncode}):\n{log[-3000:]}")
check("Traceback" not in log, f"no crash, even a caught one:\n{log[-3000:]}")
check("failed this build" not in log, f"no side step failed:\n{log[-2000:]}")
after = json.load(open(os.path.join(site, "projects.json")))["projects"]
check(len(after) >= len(before) * 0.95, f"{len(after)} projects offline vs {len(before)} committed")
sys.path.insert(0, site)
import build  # noqa: E402  (the copy's build.py, same code)
check(build.publish_check(after, before, []) == "", build.publish_check(after, before, []))
for name in ("data/build-notes.json", "sitemap.xml"):
    check(os.path.exists(os.path.join(site, name)), f"{name} written")

# ---- 2. A side step crashes: the build carries on
crash = """
import sys
import build, names, net
net.OFFLINE = True
def broken(projects):
    for p in projects:
        p.pop("people", None)      # half-done work, to be rolled back
    raise ValueError("pretend bug")
names.add = broken
build.main()
"""
run = subprocess.run([sys.executable, "-c", crash], cwd=site, capture_output=True, text=True, timeout=600)
log = run.stdout + run.stderr
check(run.returncode == 0, f"a crashing side step doesn't stop the build:\n{log[-3000:]}")
check("Developer and architect names failed this build (ValueError: pretend bug)" in log, log[-2000:])
notes = json.load(open(os.path.join(site, "data/build-notes.json")))
check("pretend bug" in json.dumps(notes), "the build notes say so")
crashed = {p["id"]: p for p in json.load(open(os.path.join(site, "projects.json")))["projects"]}
with_people = [p for p in after if p.get("people")]
check(with_people, "some projects have developer/architect names to carry over")
check(all(crashed.get(p["id"], {}).get("people") == p["people"] for p in with_people),
      "their names carried over from the last build")
shutil.rmtree(site, ignore_errors=True)

# ---- 3. The publish check
P = [dict(p) for p in before]
check(build.publish_check(P, before, []) == "", "today's data passes")
fewer = P[: int(len(P) * 0.9)]
msg = build.publish_check(fewer, before, [])
check("down from" in msg and "Publish even if projects dropped" in msg, msg)
check(build.publish_check(fewer, before, [{"id": p["id"]} for p in P[len(fewer):]]) == "", "projects hidden on purpose don't count")
os.environ["PUBLISH_ANYWAY"] = "1"
check(build.publish_check(fewer, before, []) == "", "PUBLISH_ANYWAY=1 accepts the drop")
del os.environ["PUBLISH_ANYWAY"]
bad = [dict(p) for p in P]
bad[0]["status"] = "Maybe"; bad[1]["lat"] = None; bad[2]["name"] = " "; bad[3]["id"] = bad[4]["id"]
msg = build.publish_check(bad, before, [])
check("not one of the six" in msg and "no usable location" in msg and "has no name" in msg and "share one" in msg, msg)

# ---- 4. net.py
import net  # noqa: E402
net.PAUSE = 0
answers = []
class Fake(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        code = answers.pop(0) if answers else 200
        self.send_response(code); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *a):
        pass
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}/"

net.reset(); answers[:] = [503]
with net.urlopen(url, timeout=5) as r:
    check(r.read() == b"ok", "a busy server (503) is asked again and answers")
net.reset(); answers[:] = [404]
try:
    net.urlopen(url, timeout=5); check(False, "a 404 is not retried")
except urllib.error.HTTPError as e:
    check(e.code == 404 and not answers, "a 404 fails at once")
net.reset(); answers[:] = [500, 500, 500, 500]
for _ in range(2):
    try:
        net.urlopen(url, timeout=5)
    except urllib.error.HTTPError:
        pass
check(not answers, "two requests, two tries each")
try:
    net.urlopen(url, timeout=5); check(False, "a server that's down is skipped")
except urllib.error.URLError as e:
    check("not asking again" in str(e), str(e))
net.reset(); net.OFFLINE = True
try:
    net.urlopen(url, timeout=5); check(False, "offline refuses")
except urllib.error.URLError as e:
    check("offline" in str(e), str(e))
net.OFFLINE = False
server.shutdown()

print(f"{ok} checks passed")
