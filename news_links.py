"""Automatic "In the news" links on project pages (#15, Phase 2).

news.py finds and matches stories each morning and writes
data/news-matches.json. This step, run by build.py after the edits, picks
which of those appear on each project:

- Hand-entered links (the editor's three slots, `news`) always show.
- Links you included from /admin/'s News to review (`newsApproved`) come
  next. Until the morning news run files them as matches, they're found in
  data/news-candidates.json, so an Include shows on the next build.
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
CANDIDATES = os.path.join("data", "news-candidates.json")
MAX_LINKS = 5
MAX_TV = 1


def load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return []


def apply(projects, path=MATCHES, candidates_path=CANDIDATES):
    matches = load(path)
    approved = {(p["id"], canon(u)) for p in projects for u in p.get("newsApproved") or []}
    matches += [c for c in load(candidates_path) if (c.get("project"), canon(c.get("url") or "")) in approved]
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
    # A picture shared by three or more stories is the outlet's stock art for
    # a column (The Dirt's), not a photo of the project: leave it out.
    uses = {}
    for m in matches:
        if m.get("image"):
            uses.setdefault(m["image"], set()).add(canon(m.get("url") or ""))
    for p in projects:
        p.pop("newsAuto", None)
        hand = [n for n in p.get("news") or [] if isinstance(n, dict) and n.get("url")]
        room = MAX_LINKS - len(hand)
        seen = {canon(n["url"]) for n in hand} | {canon(u) for u in p.get("newsHidden") or []}
        out, tv = [], 0
        mine = {canon(u) for u in p.get("newsApproved") or []}
        ranked = sorted(found.get(p["id"], []), key=lambda m: m.get("date") or "", reverse=True)
        ranked.sort(key=lambda m: canon(m.get("url") or "") not in mine)   # yours first, newest first within each
        for m in ranked:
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
            # The story's share picture, only when the story is about this
            # project (a roundup's picture shows some other building).
            if m.get("image") and m.get("lead") and len(uses.get(m["image"], ())) < 3:
                link["image"] = m["image"]
            out.append(link)
        if out:
            p["newsAuto"] = out
    return []
