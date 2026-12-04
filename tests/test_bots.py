"""AI crawlers and reusing the data (issue #89, phase 4): robots.txt matches
ai_bots.json; the page middleware (functions/_middleware.js, run in Node)
turns training crawlers away with a 403 and lets search engines, AI answer
bots and browsers through; /robots.txt answers everyone; _routes.json runs the
middleware on pages only and keeps the editor's routes; llms.txt, About's
"Reusing the data" and projects.csv."""
import csv, io, json, os, re, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
import ai_bots, projects_csv
from harness import load_data

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

bots = ai_bots.load(REPO)
blocked = [b["token"] for b in bots["blocked"]]
robots = open(os.path.join(REPO, "robots.txt"), encoding="utf-8").read()
check(robots == ai_bots.robots(bots), "robots.txt is current: run python3 ai_bots.py")

# robots.txt, read the way crawlers read it.
from urllib.robotparser import RobotFileParser
rp = RobotFileParser(); rp.parse(robots.splitlines())
for t in blocked:
    check(not rp.can_fetch(t, "https://projects.spokanerising.com/p/x/"), f"robots.txt: {t} kept out")
for t in bots["allowed"] + ["Mozilla/5.0"]:
    check(rp.can_fetch(t, "https://projects.spokanerising.com/p/x/"), f"robots.txt: {t} welcome")
    check(not rp.can_fetch(t, "https://projects.spokanerising.com/admin/"), f"robots.txt: {t} not in /admin/")
check("Content-Signal: search=yes, ai-input=yes, ai-train=no" in robots and "Sitemap: https://projects.spokanerising.com/sitemap.xml" in robots, "signals and sitemap")

# The middleware's list is ai_bots.json's, less the robots.txt-only switches.
mw = open(os.path.join(REPO, "functions", "_middleware.js"), encoding="utf-8").read()
listed = json.loads(re.search(r"const TRAINING_BOTS = (\[.*?\]);", mw).group(1))
check(listed == [b["token"] for b in bots["blocked"] if not b.get("robotsOnly")], f"middleware list matches ai_bots.json: {listed}")

UAS = {
    "GPTBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.4; +https://openai.com/gptbot)",
    "ClaudeBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",
    "CCBot": "CCBot/2.0 (https://commoncrawl.org/faq/)",
    "Bytespider": "Mozilla/5.0 (Linux; Android 5.0) AppleWebKit/537.36 (KHTML, like Gecko) Mobile Safari/537.36 (compatible; Bytespider; spider-feedback@bytedance.com)",
    "meta-externalagent": "meta-externalagent/1.1 (+https://developers.facebook.com/docs/sharing/webmasters/crawler)",
    "cohere-training-data-crawler": "cohere-training-data-crawler",
    "CohereBot": "Mozilla/5.0 (compatible; CohereBot/1.0; +https://cohere.com/bot)",
}
OK_UAS = [
    "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)",
    "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; OAI-SearchBot/1.4; +https://openai.com/searchbot",
    "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; ChatGPT-User/1.0; +https://openai.com/bot",
    "Mozilla/5.0 (compatible; Claude-SearchBot/1.0; +Claude-SearchBot@anthropic.com)",
    "Mozilla/5.0 (compatible; Claude-User/1.0; +Claude-User@anthropic.com)",
    "Mozilla/5.0 (compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15 (Applebot/0.1; +http://www.apple.com/go/applebot)",
    "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
    "",
]
check(set(UAS) == set(listed), "a sample user agent for every blocked bot")
d = tempfile.mkdtemp()
shutil.copy(os.path.join(REPO, "functions", "_middleware.js"), os.path.join(d, "mw.mjs"))
script = """
const mw = await import("./mw.mjs");
const run = async (ua, path = "/p/x/") => {
  const headers = new Headers(ua ? { "user-agent": ua } : {});
  const r = await mw.onRequest({ request: new Request("https://projects.spokanerising.com" + path, { headers }), next: async () => new Response("page") });
  return [r.status, await r.text()];
};
const out = { blocked: {}, ok: [], robots: {} };
for (const [k, ua] of Object.entries(%s)) { out.blocked[k] = await run(ua); out.robots[k] = (await run(ua, "/robots.txt"))[0]; }
for (const ua of %s) out.ok.push(await run(ua));
console.log(JSON.stringify(out));
""" % (json.dumps(UAS), json.dumps(OK_UAS))
open(os.path.join(d, "t.mjs"), "w").write(script)
try:
    res = subprocess.run(["node", "t.mjs"], cwd=d, capture_output=True, text=True, timeout=60)
except FileNotFoundError:
    res = None
if res is None:
    print("(no Node here: middleware not run)")
else:
    check(res.returncode == 0, res.stderr)
    out = json.loads(res.stdout)
    for k, (status, body) in out["blocked"].items():
        check(status == 403 and "AI training crawlers" in body and "/projects.csv" in body, f"{k} gets 403: {status}")
        check(out["robots"][k] == 200, f"{k} can still read robots.txt")
    for ua, (status, body) in zip(OK_UAS, out["ok"]):
        check(status == 200 and body == "page", f"let through: {ua[:60]}")
shutil.rmtree(d)

# _routes.json: the editor's routes still run; pages run the middleware;
# files that aren't pages don't.
routes = json.load(open(os.path.join(REPO, "_routes.json")))
check(routes["version"] == 1 and len(routes["include"]) + len(routes.get("exclude", [])) <= 100, "valid _routes.json")
for r in ["/api/*", "/media/*", "/oops", "/", "/p/*", "/n/*", "/d/*", "/by/*", "/projects/*", "/stats", "/about", "/glossary"]:
    check(r in routes["include"], f"_routes.json includes {r}")
for f in ["/robots.txt", "/app.js", "/styles.css", "/projects.json", "/projects.csv", "/vendor/*", "/llms.txt"]:
    check(not any(r == f or (r.endswith("*") and f.startswith(r[:-1])) for r in routes["include"]), f"{f} skips the Functions")

# llms.txt and About.
llms = open(os.path.join(REPO, "llms.txt"), encoding="utf-8").read()
check(llms.startswith("# Spokane in Progress\n\n> "), "llms.txt: title and summary")
for x in ["/projects/", "/projects.csv", "CC BY 4.0", "Spokane in Progress, projects.spokanerising.com, by Anthony Gill.", "spokanerising@gmail.com"]:
    check(x in llms, f"llms.txt has {x}")
about = open(os.path.join(REPO, "about.html"), encoding="utf-8").read()
check('id="h-reuse"' in about and "CC BY 4.0" in about and "Spokane in Progress, projects.spokanerising.com, by Anthony Gill." in about
      and 'href="/projects.csv"' in about, "About: Reusing the data")

# projects.csv: a row per project, the map's download columns.
P = load_data()["projects"]
rows = list(csv.reader(io.StringIO(projects_csv.to_csv(P))))
share = open(os.path.join(REPO, "share.js"), encoding="utf-8").read()
cols = re.findall(r'^\s+\["([a-z_0-9]+)", \(p\)', share[share.index("PROJECT_COLUMNS = ["):share.index("].map(([label, value])")], re.M)
check(rows[0] == cols, f"same columns as the map's download: {set(rows[0]) ^ set(cols)}")
check(len(rows) == len(P) + 1 and len({r[0] for r in rows[1:]}) == len(P), "a row per project")
check(all(r[-1].startswith("https://projects.spokanerising.com/p/") for r in rows[1:]), "each links to its page")
root = tempfile.mkdtemp()
check(projects_csv.write(P, root) and not projects_csv.write(P, root), "written once, then left alone")
shutil.rmtree(root)
print(f"{ok} checks passed")
