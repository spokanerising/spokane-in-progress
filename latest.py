"""The Latest page's feed (issue 242), Phase 0: the data, as a dry run.

build.py runs `update(projects)` after projects.json is written. Nothing on
the site reads the result yet: Phase 1 adds the page.

Writes:
  data/latest.json        the feed: every post from the last FEED_DAYS days,
                          newest first, plus anything held back (see below)
  data/latest-state.json  what the last build saw, so the next one can tell
                          what changed; and the posts it found that way
  data/latest-dry-run.md  the last 30 days as a readable list, for review

Two kinds of post, by where the date comes from:

  Dated by the city. Rebuilt every time from each project's milestones and
  incentives, so they carry real dates and reach back before launch:
    predev     pre-development conference filed
    filed      building permit filed
    issued     building permit issued (when a weekly permit report dates it)
    plat       final plat recorded
    council    City Council approved an incentive contract
    meters     water meters installed inside the project's parcels (movein.py)

  Noticed by the build. The city's public records don't date these, so each
  is dated the morning the daily build first saw it. Nothing before the
  first run is posted: that's history the build never saw happen.
    issued     building permit issued (when no report dated it)
    demolition demolition permit issued
    finished   the project reached Complete
    stalled    the project stalled
    homes      the city's home count changed by at least 10 homes or 50%
    document   the city posted a Hearing Examiner, land-use or Design Review
               Board decision (citydocs.py, issue 290), dated in the last
               DOC_DAYS days, so old papers found later never post
    rental     the project appeared in the city's rental registry (movein.py;
               dated the day a build first saw it). Not posted when the
               registration moved it to Complete: "finished" says it.

Guards (from the dry runs and the change log's history):
  - A stage or home count has to hold for two builds in a row before it's
    posted, so a record that flips back and forth posts nothing. The post
    takes the date it was first seen.
  - When one build finds more than HOLD_OVER posts of one kind (a rule change
    or a backfill, not a real day's news), they're held, not posted. Phase 3
    shows them in /admin/.

Standard library only.
"""

import json
import os
import re
from collections import defaultdict
from datetime import date, timedelta

import milestones

FEED = os.path.join("data", "latest.json")
STATE = os.path.join("data", "latest-state.json")
DRY_RUN = os.path.join("data", "latest-dry-run.md")
NEWS = os.path.join("data", "news-matches.json")
FEED_DAYS = 365
LOG_MAX = 3000
OLD_FINISH = 60           # days: a finish date older than this is never announced
HOLD_OVER = 25
DOC_DAYS = 45
DOC_WHO = {"he": "Hearing Examiner decision", "landuse": "Land-use decision", "drb": "Design Review Board recommendations"}
BUILDING = set(milestones.BUILDING)
ISSUED = re.compile(r"^issued", re.I)
FINAL = re.compile(r"^(co final|final|final inspection done|finaled|completed|closed)", re.I)
PROGRAMS = {"mfte": "multifamily tax exemption (MFTE)", "p2p": "Parking 2 People",
            "conversion": "Commercial Conversion"}
WORDS = "zero one two three four five six seven eight nine".split()


def today_pacific():
    import pipeline_history
    return pipeline_history.today_pacific()


def load(path, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def save(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1, sort_keys=True, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, path)


# ---------- words ----------

def num(n):
    """AP style in sentences: one through nine spelled out, 10 and up as figures."""
    return WORDS[n] if 0 <= n < 10 else f"{n:,}"


def homes(n):
    return f"{num(n)} home{'' if n == 1 else 's'}"


def where(p):
    """', 12 homes in Logan' / ' in Logan' / ''"""
    out = f", {homes(p['units'])}" if p.get("units") else ""
    return out + (f" in {p['neighborhood']}" if p.get("neighborhood") else "")


def curly(text):
    return (text or "").replace("'", "’")


def sentence(kind, p, extra=None):
    p = dict(p, name=curly(p.get("name") or p.get("address") or "a project"), neighborhood=curly(p.get("neighborhood")))
    name, extra = p["name"], extra or {}
    if kind == "predev":
        return f"Pre-development conference filed for {name}{where(p)}."
    if kind == "filed":
        n = extra.get("of") or 1
        lead = "Building permit filed" if n == 1 else f"First of {num(n)} building permits filed"
        return f"{lead} for {name}{where(p)}."
    if kind == "issued":
        n = extra.get("count") or 1
        lead = "Building permit issued" if n == 1 else f"{num(n).capitalize()} building permits issued"
        return f"{lead} for {name}{where(p)}."
    if kind == "demolition":
        clear = f", clearing the site for {homes(p['units'])}" if p.get("units") else ""
        return f"Demolition permit issued for {name}{clear}" + (f" in {p['neighborhood']}." if p.get("neighborhood") else ".")
    if kind == "finished":
        return f"Construction finished on {name}{where(p)}."
    if kind == "stalled":
        why = ("its building permits expired or were withdrawn" if extra.get("from") == "Applied"
               else "no city filings in 18 months")
        return f"{name}{where(p)}, has stalled: {why}."
    if kind == "homes":
        old, new = extra["from"], extra["to"]
        dirn = "up" if new > old else "down"
        place = f" in {p['neighborhood']}" if p.get("neighborhood") else ""
        return f"The city’s records now show {homes(new)} for {name}{place}, {dirn} from {num(old)}."
    if kind == "plat":
        return f"Final plat recorded for {name}{where(p)}."
    if kind == "meters":
        n = extra.get("count") or 1
        lead = "Water meter installed" if n == 1 else f"First of {num(n)} water meters installed"
        return f"{lead} at {name}{where(p)}, a late step in construction."
    if kind == "rental":
        return f"{name}{where(p)}, is now registered with the city as a rental."
    if kind == "document":
        return f"{DOC_WHO.get(extra.get('docSource'), 'City document')} posted for {name}{where(p)}."
    if kind == "council":
        prog = PROGRAMS.get(extra.get("program"), "an incentive")
        a = "an" if prog[0].lower() in "aeiou" else "a"
        return f"City Council approved {a} {prog} contract for {name}{where(p)}."
    return name


def post(kind, day, p, detected, extra=None, key=""):
    out = {"id": f"{kind}:{p['id']}:{day}{':' + key if key else ''}", "kind": kind, "source": "council" if kind == "council" else "city",
           "date": day, "project": p["id"], "name": p.get("name") or "", "neighborhood": p.get("neighborhood") or "",
           "stage": p.get("status") or "", "homes": p.get("units") if isinstance(p.get("units"), int) else None,
           "text": sentence(kind, p, extra)}
    if p.get("stalledFrom"):
        out["stalledFrom"] = p["stalledFrom"]
    if detected:
        out["detected"] = True
    if extra:
        out.update({k: v for k, v in extra.items() if k in ("count", "of", "from", "to", "program", "docSource", "url", "record")})
    return out


# ---------- dated by the city ----------

ROUNDUP = re.compile(r"^the dirt\b", re.I)    # roundup columns; news.py marks them too
FIRST_OF = re.compile(r"^First of (\d+) building permits filed")
METERS = re.compile(r"^(?:Water meter installed|First of (\d+) water meters installed)")


def dated_posts(projects, since):
    out = []
    for p in projects:
        for m in p.get("milestones") or []:
            d, label = m.get("date") or "", m.get("label") or ""
            if m.get("estimated") or d < since:
                continue
            if label.startswith("Pre-development conference filed"):
                out.append(post("predev", d, p, False))
            elif label.startswith("Building permit filed"):
                out.append(post("filed", d, p, False))
            elif FIRST_OF.match(label):
                out.append(post("filed", d, p, False, {"of": int(FIRST_OF.match(label).group(1))}))
            elif label.startswith("Building permit issued"):
                out.append(post("issued", d, p, False))
            elif label.startswith("Final plat recorded"):
                out.append(post("plat", d, p, False))
            elif METERS.match(label):
                n = int(METERS.match(label).group(1) or 1)
                out.append(post("meters", d, p, False, {"count": n} if n > 1 else None))
            elif label.startswith("Registered as a rental"):
                if not (p.get("stageSource") or "").startswith("city rental registry"):
                    out.append(post("rental", d, p, True))
        for i in p.get("incentives") or []:
            d = i.get("date") or ""
            if d >= since and i.get("program") in PROGRAMS:
                out.append(post("council", d, p, False, {"program": i["program"]}, key=i["program"]))
    # The same filing listed twice on one project and day: once.
    seen, uniq = set(), []
    for x in out:
        if x["id"] not in seen:
            seen.add(x["id"])
            uniq.append(x)
    return uniq


# ---------- noticed by the build ----------

def decisions(p):
    """{url: (source, record, date)} for the decisions among a project's city documents."""
    return {d["url"]: (g.get("source"), g.get("record") or "", d.get("date") or "")
            for g in p.get("cityDocs") or [] for d in g.get("docs") or []
            if d.get("url") and (g.get("source") == "drb" or re.search(r"\bdecision\b", d.get("title") or "", re.I))}


def recent_doc(d, day):
    """A decision dated in the last DOC_DAYS days. A year alone counts only in
    its own year and from the city's whole lists (Hearing Examiner, board),
    which the build reads in full every day."""
    source, _, when = d
    if re.match(r"^\d{4}-\d{2}-\d{2}$", when):
        return when >= (date.fromisoformat(day) - timedelta(days=DOC_DAYS)).isoformat()
    return source in ("he", "drb") and when == day[:4]


def snap(p):
    units = p.get("units") if isinstance(p.get("units"), int) and p["units"] > 0 else None
    return {"status": p.get("status") or "", "stalledFrom": p.get("stalledFrom") or "", "units": units,
            "docs": sorted(decisions(p)),
            "permits": {x["id"]: x.get("status") or "" for x in p.get("permits") or []
                        if x.get("id") and (x.get("type") in BUILDING or "demolition" in (x.get("type") or "").lower())}}


def big_change(old, new):
    return bool(old and new and old != new and (abs(new - old) >= 10 or abs(new - old) >= 0.5 * old))


def report_dates(p):
    """Issue dates a weekly permit report gave this project (dated posts have these)."""
    return [m["date"] for m in p.get("milestones") or []
            if (m.get("label") or "").startswith("Building permit issued") and not m.get("estimated")]


def noticed(before, p, pending, day):
    """Posts for one project since its last snapshot. `pending` holds a stage
    or home count seen once, waiting for a second build to confirm it."""
    now, out = snap(p), []
    by_id = {x["id"]: x for x in p.get("permits") or [] if x.get("id")}
    issued, demo = 0, 0
    for pid, status in now["permits"].items():
        old = before["permits"].get(pid)
        was_done = old is not None and (ISSUED.match(old) or FINAL.match(old))
        if ISSUED.match(status) and not was_done:
            if by_id[pid].get("type") in BUILDING:
                issued += 1
            else:
                demo += 1
    recent = (date.fromisoformat(day) - timedelta(days=30)).isoformat()
    if issued and not any(d >= recent for d in report_dates(p)):
        out.append(post("issued", day, p, True, {"count": issued} if issued > 1 else None))
    if demo:
        out.append(post("demolition", day, p, True))

    # Stage: finished or stalled, once it has held for two builds.
    # One finished more than OLD_FINISH days ago (finals.py) is a correction, not news.
    if now["status"] == "Complete" and p.get("stageSinceExact") and (p.get("statusUpdated") or day) < (
            date.fromisoformat(day) - timedelta(days=OLD_FINISH)).isoformat():
        before["status"], before["units"] = "Complete", now["units"] or before["units"]
    wait = pending.get("status")
    if now["status"] != before["status"] and now["status"] in ("Complete", "Stalled"):
        if wait and wait["value"] == now["status"]:
            kind = "finished" if now["status"] == "Complete" else "stalled"
            extra = {"from": now["stalledFrom"]} if kind == "stalled" else None
            out.append(post(kind, wait["seen"], p, True, extra))
            pending.pop("status")
            before["status"], before["stalledFrom"] = now["status"], now["stalledFrom"]
        else:
            pending["status"] = {"value": now["status"], "seen": day}
    else:
        pending.pop("status", None)
        before["status"], before["stalledFrom"] = now["status"], now["stalledFrom"]

    # Home count: a big change, once it has held for two builds.
    wait = pending.get("units")
    if big_change(before["units"], now["units"]):
        if wait and wait["value"] == now["units"]:
            out.append(post("homes", wait["seen"], p, True, {"from": before["units"], "to": now["units"]}))
            pending.pop("units")
            before["units"] = now["units"]
        else:
            pending["units"] = {"value": now["units"], "seen": day}
    else:
        pending.pop("units", None)
        if now["units"]:
            before["units"] = now["units"]
    # City documents: a new decision, if it's recent. A snapshot from before
    # this existed has no "docs", so the first build only takes note.
    if "docs" in before:
        found = decisions(p)
        for url in now["docs"]:
            if url not in before["docs"] and recent_doc(found[url], day):
                src, record, _ = found[url]
                out.append(post("document", day, p, True, {"docSource": src, "url": url, "record": record}, key=record or url[-40:]))
    before["docs"] = now["docs"]
    before["permits"] = now["permits"]
    return out


def observe(projects, state, day):
    """Compare with the last build. Returns the new posts and the held ones."""
    snaps, pendings = state.setdefault("snapshot", {}), state.setdefault("pending", {})
    if not state.get("since"):
        state["since"] = day
        for p in projects:
            if p.get("id"):
                snaps[p["id"]] = snap(p)
        return [], []
    found = []
    for p in projects:
        pid = p.get("id")
        if not pid:
            continue
        if pid not in snaps:          # new to the map: its history isn't news here
            snaps[pid] = snap(p)
            continue
        pend = pendings.setdefault(pid, {})
        found += noticed(snaps[pid], p, pend, day)
        if not pend:
            pendings.pop(pid, None)
    by_kind = defaultdict(list)
    for x in found:
        by_kind[x["kind"]].append(x)
    posts, held = [], []
    for kind, rows in by_kind.items():
        if len(rows) > HOLD_OVER:
            held.append({"day": day, "kind": kind, "count": len(rows), "posts": rows})
        else:
            posts += rows
    return posts, held


# ---------- news ----------

def news_posts(matches, names, since):
    """One post per story, with every project it matched."""
    by_url = {}
    for m in matches:
        d = m.get("date") or ""
        if d < since or m.get("project") not in names:
            continue
        x = by_url.setdefault(m["url"], {"id": "news:" + m["url"], "kind": "news", "source": "news", "date": d,
                                         "outlet": m.get("outlet", ""), "headline": m.get("headline", ""),
                                         "url": m["url"], "link": m.get("link") or m["url"], "projects": [], "names": []})
        if m["project"] not in x["projects"]:
            x["projects"].append(m["project"])
            x["names"].append(names[m["project"]])
        if m.get("image") and m.get("lead") and not x.get("photo"):
            x["photo"] = m["image"]                 # only when the story is about this project
        if m.get("roundup") or ROUNDUP.search(m.get("headline", "")):
            x["roundup"] = True
    return list(by_url.values())


# ---------- context lines and threads (Phase 2) ----------

AP = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
LARGEST_MIN = 10          # homes: smaller filings are never "the largest"
LARGEST_GAP = 120         # days: "largest since" only when the last bigger one is this far back
FIRST_GAP = 180           # days: "first in the neighborhood" only this long after the records begin
THREAD_DAYS = 120         # a story gathers its projects' city posts from this many days before
THREAD_MAX = 3
THINGS = {"filed": "housing permit filed", "predev": "pre-development conference filed"}
# Comparisons only look back to the day the map's records are complete from:
# projects finished before it aren't kept (build.py COMPLETE_SINCE), so an
# older filing may be missing and "the first" or "the largest" could be wrong.
RECORDS_FROM = "2026-01-01"


def since_words(start, day):
    """'in 2026' within the records' first year, else 'since Jan. 1, 2026'."""
    if day[:4] == start[:4]:
        return f"in {start[:4]}"
    return f"since {AP[int(start[5:7]) - 1]} {int(start[8:10])}, {start[:4]}"


def history(projects):
    """Every dated filing on record (not just the past year), for "first" and
    "largest" claims: {kind: [(date, homes, neighborhood, project id, name)]}."""
    out = defaultdict(list)
    for p in projects:
        for x in dated_posts([p], RECORDS_FROM):
            if x["kind"] in THINGS:
                out[x["kind"]].append((x["date"], x["homes"] or 0, p.get("neighborhood") or "", p["id"], curly(x["name"])))
    for rows in out.values():
        rows.sort()
    return out


def context(posts, projects):
    """One line under a city post, only when something about it stands out
    and the data can say so for certain. Permits issued aren't ranked: their
    dates are patchy (issue 242), so "largest since" could be wrong."""
    import pages
    import project_facts as F
    by_id = {p["id"]: p for p in projects}
    past, tables = history(projects), pages.pace_tables(projects)
    start = RECORDS_FROM
    for x in posts:
        p = by_id.get(x.get("project"))
        if not p or x["kind"] == "news":
            continue
        line = ""
        if x["kind"] in ("issued", "finished"):
            first = F.first_filed(p)
            if first and first < x["date"]:
                m = F.months_between(first, x["date"])
                span = (f"{(date.fromisoformat(x['date']) - date.fromisoformat(first)).days} days" if m < 1
                        else F.span_words(m))
                verb = "Issued" if x["kind"] == "issued" else "Finished"
                line = f"{verb} {span} after its first permit was filed."
                key = (pages.pace_group(p), "Approved")
                others = [n for i, n in tables.get(key, []) if i != p["id"]]
                if x["kind"] == "issued" and m >= 1 and len(others) >= pages.PACE_MIN:
                    med = round(pages.median(others))
                    what = pages.PACE_WORDS[key[0]]
                    compare = ("about the same as the median" if abs(m - med) <= 1
                               else f"{'faster' if m < med else 'slower'} than the median of {F.span_words(med)}")
                    line = f"{verb} {span} after its first permit was filed, {compare} for similar projects ({what})."
        elif x["kind"] in THINGS and x["kind"] in past:
            rows, hood = past[x["kind"]], p.get("neighborhood") or ""
            earlier = [r for r in rows if r[0] < x["date"]]
            thing = THINGS[x["kind"]]
            far = x["date"] >= start and (date.fromisoformat(x["date"]) - date.fromisoformat(start)).days >= FIRST_GAP
            if (x.get("homes") or 0) >= LARGEST_MIN:
                bigger = [r for r in earlier if r[1] >= x["homes"] and r[3] != x["project"]]
                if not bigger and far:
                    line = f"The largest {thing} {since_words(start, x['date'])}."
                elif x["date"] >= start and bigger and (date.fromisoformat(x["date"]) - date.fromisoformat(bigger[-1][0])).days >= LARGEST_GAP:
                    d, n, _, _, name = bigger[-1]
                    when = f"{MONTHS[int(d[5:7]) - 1]}" + ("" if d[:4] == x["date"][:4] else f" {d[:4]}")
                    line = f"The largest {thing} since {name} ({n:,} homes) in {when}."
            if not line and hood and far and not any(r[2] == hood for r in earlier):
                line = f"The first {thing} in {curly(hood)} {since_words(start, x['date'])}."
        elif x["kind"] == "homes":
            line = "The map and its totals now use the new number."
        if line:
            x["context"] = line
        else:
            x.pop("context", None)


def threads(posts):
    """A news story gathers the city posts about its projects from the months
    before it, oldest first, so the feed reads filed, then covered. Each city
    post joins one story at most: the first one after it."""
    taken = set()
    for story in sorted((x for x in posts if x["kind"] == "news"), key=lambda x: x["date"]):
        start = (date.fromisoformat(story["date"]) - timedelta(days=THREAD_DAYS)).isoformat()
        rows = sorted((x for x in posts if x["kind"] != "news" and x["project"] in story["projects"]
                       and start <= x["date"] <= story["date"] and x["id"] not in taken), key=lambda x: (x["date"], x["id"]))
        rows = rows[-THREAD_MAX:]
        if rows:
            story["thread"] = [x["id"] for x in rows]
            for x in rows:
                taken.add(x["id"])
                x["inThread"] = story["id"]
        else:
            story.pop("thread", None)


# ---------- what the page needs besides the posts ----------

TALLY_DAYS = 28


def card(p):
    """A project as the page's cards show it: as it stands today."""
    out = {"name": p.get("name") or p.get("address") or "", "stage": p.get("status") or ""}
    if isinstance(p.get("units"), int) and p["units"] > 0:
        out["homes"] = p["units"]
    for key, field in (("neighborhood", "neighborhood"), ("stalledFrom", "stalledFrom")):
        if p.get(field):
            out[key] = p[field]
    if p.get("latestHidden"):
        out["latestHidden"] = p["latestHidden"]       # the editor adds to this list
    return out


def wrapup(posts, day):
    """The weekly wrap-up in the desktop sidebar: the past seven days, and
    homes filed by month this year (filings have complete dates; permits
    issued don't, so they aren't charted)."""
    cut = (date.fromisoformat(day) - timedelta(days=6)).isoformat()
    week = [x for x in posts if x["date"] >= cut]
    homes = lambda rows, kind: sum(x.get("homes") or 0 for x in rows if x["kind"] == kind)
    months = defaultdict(int)
    for x in posts:
        if x["kind"] == "filed" and x["date"] >= RECORDS_FROM:
            months[x["date"][:7]] += x.get("homes") or 0
    first = max(RECORDS_FROM[:7], (date.fromisoformat(day[:8] + "01") - timedelta(days=330)).isoformat()[:7])
    keys, y, m = [], int(first[:4]), int(first[5:7])
    while f"{y:04d}-{m:02d}" <= day[:7]:
        keys.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    chart = [{"month": k, "homes": months.get(k, 0)} for k in keys]
    done = chart[:-1]                       # the current month is only partway through
    out = {"from": cut, "to": day, "permitted": homes(week, "issued"), "finished": homes(week, "finished"),
           "proposals": sum(x["kind"] == "predev" for x in week), "filed": chart}
    if len(done) >= 3:
        last, avg = done[-1], round(sum(c["homes"] for c in done) / len(done))
        name = MONTHS[int(last["month"][5:7]) - 1]
        if abs(last["homes"] - avg) <= max(2, avg // 10):
            how = "about the same as"
        else:
            how = "above" if last["homes"] > avg else "below"
        out["sentence"] = (f"{name}’s {last['homes']:,} homes filed is {how} "
                           f"the monthly average of {avg:,} since {MONTHS[int(done[0]['month'][5:7]) - 1]}.")
    return out


def most_covered(matches, names, day, limit=5):
    """Projects with the most stories in the past two years (two or more)."""
    since = (date.fromisoformat(day) - timedelta(days=730)).isoformat()
    count = defaultdict(int)
    for x in news_posts(matches, names, since):
        for pid in x["projects"]:
            count[pid] += 1
    rows = sorted(((n, pid) for pid, n in count.items() if n >= 2), key=lambda r: (-r[0], names[r[1]]))
    return [{"project": pid, "stories": n} for n, pid in rows[:limit]]


def rss(feed, origin="https://projects.spokanerising.com"):
    """data/latest.xml: the newest 50 posts as an RSS feed."""
    from email.utils import format_datetime
    from datetime import datetime, timezone
    from xml.sax.saxutils import escape as x_
    items = []
    for x in feed["posts"][:50]:
        when = format_datetime(datetime.fromisoformat(x["date"] + "T12:00:00").replace(tzinfo=timezone.utc))
        if x["kind"] == "news":
            title, link = f"{x['outlet']}: {x['headline']}", x["link"]
            body = ("In this roundup: " if x.get("roundup") else "Mentions: ") + ", ".join(feed["projects"][p]["name"] for p in x["projects"]
                                                                                        if p in feed["projects"])
        else:
            title, link = x["text"], f"{origin}/p/{x['project']}/"
            body = x.get("context") or x["text"]
        items.append(f"<item><title>{x_(title)}</title><link>{x_(link)}</link>"
                     f"<guid isPermaLink=\"false\">{x_(x['id'])}</guid><pubDate>{when}</pubDate>"
                     f"<description>{x_(body)}</description></item>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
            "<title>Spokane in Progress: Latest</title>"
            f"<link>{origin}/latest</link>"
            "<description>What’s new in Spokane housing: permits filed and issued, projects finished or stalled, "
            "council incentive votes, and local news about projects on the map.</description>"
            "<language>en-us</language>" + "".join(items) + "</channel></rss>\n")


def tally(posts, day):
    """The page's opening numbers: the last four weeks of posts."""
    cut = (date.fromisoformat(day) - timedelta(days=TALLY_DAYS - 1)).isoformat()
    recent = [x for x in posts if x["date"] >= cut]
    homes = lambda kind: sum(x.get("homes") or 0 for x in recent if x["kind"] == kind)
    return {"days": TALLY_DAYS, "from": cut, "permitted": homes("issued"), "finished": homes("finished"),
            "filed": homes("filed"), "proposals": sum(x["kind"] == "predev" for x in recent),
            "stories": sum(x["kind"] == "news" for x in recent),
            "covered": len({pid for x in recent if x["kind"] == "news" for pid in x["projects"]})}


# ---------- the run ----------

def dry_run(feed, names, day):
    cut = (date.fromisoformat(day) - timedelta(days=30)).isoformat()
    rows = [x for x in feed["posts"] if x["date"] >= cut]
    lines = [f"# Latest: dry run ({day})", "",
             "What the Latest page (issue 242) would show for the last 30 days. Nothing on the site reads this yet.", "",
             f"Watching since {feed['since']}. {len(rows)} posts.", ""]
    for x in rows:
        when = x["date"] + (" (noticed)" if x.get("detected") else "")
        if x["kind"] == "news":
            photo = " · photo" if x.get("photo") else ""
            lines.append(f"- {when} · news · {x['outlet']}: [{x['headline']}]({x['link']}) → {', '.join(x['names'])}{photo}")
        else:
            lines.append(f"- {when} · {x['kind']} · {x['text']}")
    if feed["held"]:
        lines += ["", "## Held back (more than %d of one kind in one build)" % HOLD_OVER, ""]
        lines += [f"- {h['day']} · {h['kind']}: {h['count']} posts" for h in feed["held"]]
    return "\n".join(lines) + "\n"


def update(projects, day=None, feed_path=FEED, state_path=STATE, news_path=NEWS, dry_path=DRY_RUN):
    day = day or today_pacific()
    state = load(state_path, {})
    first = not state.get("since")
    new, held = observe(projects, state, day)
    if not first:
        state["log"] = sorted(state.get("log", []) + new, key=lambda x: (x["date"], x["id"]), reverse=True)[:LOG_MAX]
        state["held"] = (state.get("held", []) + held)[-50:]
    save(state_path, state)

    since = (date.fromisoformat(day) - timedelta(days=FEED_DAYS)).isoformat()
    names = {p["id"]: p.get("name") or "" for p in projects if p.get("id")}
    by_id = {}
    for x in dated_posts(projects, since) + [x for x in state.get("log", []) if x["date"] >= since]:
        by_id.setdefault(x["id"], x)
    posts = list(by_id.values()) + news_posts(load(news_path, []), names, since)
    # A noticed "issued" that a weekly report later dated is the same event: keep the dated one.
    report = defaultdict(list)
    for x in posts:
        if x["kind"] == "issued" and not x.get("detected"):
            report[x["project"]].append(date.fromisoformat(x["date"]))
    posts = [x for x in posts if not (x["kind"] == "issued" and x.get("detected") and any(
        abs((d - date.fromisoformat(x["date"])).days) <= 30 for d in report[x["project"]]))]
    # Posts hidden on the Latest page (the editor's Hide, saved as latestHidden
    # on the post's project), and posts about projects no longer on the map.
    hidden = {h for p in projects for h in p.get("latestHidden") or []}
    posts = [x for x in posts if x["id"] not in hidden and (x.get("project") in names if "project" in x else x["projects"])]
    posts.sort(key=lambda x: (x["date"], x["source"] == "news", x["id"]), reverse=True)
    posts = [dict(x) for x in posts]          # the log's own copies stay as they were
    for x in posts:
        x.pop("inThread", None)
    context(posts, projects)
    threads(posts)
    covered = most_covered(load(news_path, []), names, day)
    used = ({x["project"] for x in posts if "project" in x} | {pid for x in posts for pid in x.get("projects", [])}
            | {r["project"] for r in covered})
    feed = {"since": state["since"], "built": day, "posts": posts, "tally": tally(posts, day),
            "week": wrapup(posts, day), "mostCovered": covered,
            "projects": {p["id"]: card(p) for p in projects if p.get("id") in used},
            "held": [{k: h[k] for k in ("day", "kind", "count")} for h in state.get("held", [])]}
    save(feed_path, feed)
    with open(os.path.join(os.path.dirname(feed_path) or ".", "latest.xml"), "w", encoding="utf-8") as handle:
        handle.write(rss(feed))
    with open(dry_path, "w", encoding="utf-8") as handle:
        handle.write(dry_run(feed, names, day))
    kinds = defaultdict(int)
    for x in posts:
        kinds[x["kind"]] += 1
    print(f"Latest feed: {len(posts)} posts ({', '.join(f'{k} {v}' for k, v in sorted(kinds.items()))}); "
          f"{len(new)} noticed today, {sum(h['count'] for h in held)} held.")
    return feed


KIND_WORDS = {"issued": "permits issued", "demolition": "demolition permits", "finished": "projects finished",
              "stalled": "projects stalled", "homes": "home-count changes", "document": "city decisions",
              "meters": "water meter installs", "rental": "rental registrations"}


def run(projects):
    """build.py's step: the feed, plus a build note for /admin/ about any
    updates held back in the past week (they show under Needs you)."""
    feed = update(projects)
    week = (date.fromisoformat(feed["built"]) - timedelta(days=6)).isoformat()
    return [f"Latest: {h['count']} {KIND_WORDS.get(h['kind'], h['kind'])} were held back on {AP[int(h['day'][5:7]) - 1]} "
            f"{int(h['day'][8:10])}: more than {HOLD_OVER} of one kind in one build usually means a rule change or a backfill, "
            "not news. They aren't posted; ask Claude to post them if they're real."
            for h in feed["held"] if h["day"] >= week]
