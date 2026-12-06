"""Automatic "In the news" links on project pages (#15, Phase 2).

news.py finds and matches stories each morning and writes
data/news-matches.json. This step, run by build.py after the edits, picks
which of those appear on each project:

- Hand-entered links (the editor's three slots, `news`) always show.
- Automatic links fill the rest, up to five links in all, newest first.
- A link removed in the editor (`newsHidden`) never comes back.
- No duplicates: addresses are compared without tracking codes, www. or a
  trailing slash.
- One TV link at most (KHQ, KREM, KXLY together) among the automatic links.

The result is `newsAuto` on each project; project_facts.py shows both lists
together. A match follows its project if the project's id changes, through
the permit numbers stored with it.
"""
import json
import os

from news import canon

MATCHES = os.path.join("data", "news-matches.json")
MAX_LINKS = 5
MAX_TV = 1


def apply(projects, path=MATCHES):
    try:
        with open(path, encoding="utf-8") as handle:
            matches = json.load(handle)
    except FileNotFoundError:
        matches = []
    ids = {p["id"] for p in projects}
    by_permit = {}
    for p in projects:
        for n in p.get("permitNumbers") or []:
            by_permit.setdefault(n.upper(), p["id"])
    found = {}
    for m in matches:
        pid = m.get("project")
        if pid not in ids:   # the project's id changed: follow its permits
            pid = next((by_permit[n.upper()] for n in m.get("permits") or [] if n.upper() in by_permit), None)
        if pid:
            found.setdefault(pid, []).append(m)
    for p in projects:
        p.pop("newsAuto", None)
        hand = [n for n in p.get("news") or [] if isinstance(n, dict) and n.get("url")]
        room = MAX_LINKS - len(hand)
        seen = {canon(n["url"]) for n in hand} | {canon(u) for u in p.get("newsHidden") or []}
        out, tv = [], 0
        for m in sorted(found.get(p["id"], []), key=lambda m: m.get("date") or "", reverse=True):
            key = canon(m.get("link") or m.get("url") or "")
            if len(out) >= room or not key or key in seen or (m.get("tv") and tv >= MAX_TV):
                continue
            seen.add(key)
            tv += bool(m.get("tv"))
            link = {"url": m.get("link") or m["url"]}
            for k in ("headline", "outlet", "date"):
                if m.get(k):
                    link[k] = m[k]
            if m.get("column"):
                link["column"] = True
            out.append(link)
        if out:
            p["newsAuto"] = out
    return []
