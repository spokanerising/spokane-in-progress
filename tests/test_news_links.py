"""news_links.py (#15, Phase 2): which automatic news links appear on a
project, and how project_facts.py shows them with the hand-entered ones."""
import json, os, sys, tempfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
os.chdir(REPO)
import news_links, project_facts, edits

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

def m(pid, url, date, **kw):
    return {"project": pid, "permits": kw.pop("permits", []), "url": url, "link": url, "headline": "H " + url[-1],
            "outlet": kw.pop("outlet", "The Spokesman-Review"), "date": date, "tier": "strong", "why": "address", **kw}

MATCHES = [
    m("a", "https://spokesman.com/s/1", "2026-01-01"),
    m("a", "https://spokesman.com/s/2", "2025-01-01"),
    m("a", "https://khq.com/s/3", "2026-03-01", outlet="KHQ", tv=True),
    m("a", "https://krem.com/s/4", "2026-02-01", outlet="KREM", tv=True),
    m("a", "https://spokanejournal.com/s/5", "2024-01-01"),
    m("a", "https://spokanejournal.com/s/6", "2023-01-01"),
    m("a", "https://spokanejournal.com/s/7", "2022-01-01"),
    m("b", "https://spokesman.com/s/1", "2026-01-01"),
    m("b", "https://inlander.com/news/spokane-rising-8", "2021-01-01", outlet="The Inlander", column=True),
    m("old-id", "https://spokesman.com/s/9", "2026-05-01", permits=["B2600001BLDC"]),
    m("gone", "https://spokesman.com/s/0", "2026-05-01", permits=["B9999999BLDC"]),
]

def run(projects):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(MATCHES, f)
    check(news_links.apply(projects, f.name) == [], "no warnings")
    os.remove(f.name)
    return {p["id"]: p.get("newsAuto", []) for p in projects}

hand3 = [{"url": f"https://www.spokesman.com/s/{i}/?utm_source=x", "headline": "Mine"} for i in (1, 2, 5)]
got = run([
    {"id": "a", "news": [], "permitNumbers": []},
    {"id": "a3", "news": hand3, "permitNumbers": []},
    {"id": "b", "news": [], "newsHidden": ["https://www.spokesman.com/s/1/"], "permitNumbers": []},
    {"id": "new-id", "permitNumbers": ["B2600001BLDC"]},
])
urls = [n["url"] for n in got["a"]]
check(len(urls) == 5, f"five links at most: {urls}")
check(urls == ["https://khq.com/s/3", "https://spokesman.com/s/1", "https://spokesman.com/s/2",
               "https://spokanejournal.com/s/5", "https://spokanejournal.com/s/6"], f"newest kept, one TV (the newest), oldest dropped: {urls}")
check(not any("krem" in u for u in urls), "a second TV story is left out")
check(got["a3"] == [], "no automatic links for a match on another project")
proj = {"id": "a", "news": hand3, "permitNumbers": []}
got2 = run([proj])
check([n["url"] for n in got2["a"]] == ["https://khq.com/s/3", "https://spokanejournal.com/s/5"],
      f"three hand links leave room for two, without duplicating them (tracking codes, www., slash ignored): {got2['a']}")
check([n["url"] for n in got["b"]] == ["https://inlander.com/news/spokane-rising-8"] and got["b"][0]["column"],
      f"a removed link never comes back; columns keep their flag: {got['b']}")
check([n["url"] for n in got["new-id"]] == ["https://spokesman.com/s/9"], "a match follows its project's new id through the permits")
check(all("tier" not in n and "why" not in n for v in got.values() for n in v), "only display fields are kept")

# Phase 3: a link you included from /admin/ shows straight away (from the
# candidates file), ahead of the automatic ones, and counts toward the five.
with tempfile.TemporaryDirectory() as tmp:
    mp, cp = os.path.join(tmp, "m.json"), os.path.join(tmp, "c.json")
    json.dump(MATCHES, open(mp, "w"))
    json.dump([m("a", "https://www.spokanejournal.com/s/x/", "2019-01-01", tier="possible"),
               m("a", "https://spokanejournal.com/s/y", "2019-01-01", tier="possible")], open(cp, "w"))
    proj = {"id": "a", "news": [], "newsApproved": ["https://spokanejournal.com/s/x"], "permitNumbers": []}
    news_links.apply([proj], mp, cp)
    urls = [n["url"] for n in proj["newsAuto"]]
    check(urls[0] == "https://www.spokanejournal.com/s/x/" and len(urls) == 5 and "https://spokanejournal.com/s/y" not in urls,
          f"an included link first, even when older; one not included stays out: {urls}")

# The page: your links and the automatic ones together, columns first, then newest.
html = project_facts.news_section({"news": [{"url": "https://a.com/x", "headline": "Mine", "date": "2024-06-01"}],
                                   "newsAuto": got["b"] + [{"url": "https://spokesman.com/s/1", "headline": "Auto", "date": "2026-01-01"}]})
order = [html.index(s) for s in ("spokane-rising-8", "s/1", "a.com/x")]
check(order == sorted(order), f"column first, then newest first: {html}")
check("Some links found automatically from local news outlets." in html, "the source line when any link is automatic")
check("found automatically" not in project_facts.news_section({"news": [{"url": "https://a.com/x"}]}), "no source line for hand links only")
check(project_facts.news_section({}) == "", "no section without links")

# The edit field.
check(edits.read_value("newsHidden", ["https://a.com/x", " https://b.com/y "], None) == ["https://a.com/x", "https://b.com/y"],
      "newsHidden saves a list of addresses")

# Structured data: each link on the page is a NewsArticle about the Place.
import pages
ld = pages.place_ld({"name": "X", "news": [{"url": "https://a.com/x", "headline": "Mine", "outlet": "RANGE", "date": "2024-06-01"}],
                     "newsAuto": [{"url": "https://spokesman.com/s/1"}, {"url": "javascript:alert(1)"}]}, "https://p/x/")
check([a["url"] for a in ld["subjectOf"]] == ["https://a.com/x", "https://spokesman.com/s/1"]
      and ld["subjectOf"][0] == {"@type": "NewsArticle", "url": "https://a.com/x", "headline": "Mine", "datePublished": "2024-06-01",
                                 "publisher": {"@type": "Organization", "name": "RANGE"}}, f"NewsArticle per link: {ld}")
check("subjectOf" not in pages.place_ld({"name": "X"}, "https://p/x/"), "none without links")

print(f"news links: {ok} checks passed")
