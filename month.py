"""This month in housing (issue 60): a page a month at /month/<YYYY-MM>/, and a
shorter version of the same month to paste into Substack.

  python3 month.py --read    reads the city's monthly reports (permit_reports.py does this in the refresh)
  python3 month.py           writes the pages from the saved data
  python3 month.py --draw    draws the pictures the newsletter and link previews use (cards.py does this)

Where the facts come from:
  data/month-reports.json  what each monthly city report says (read_reports)
  data/latest.json         the month's filings, council votes and news stories
  data/page-text.json      Anthony's own words ("month": {"2026-10": {title, note, text: {key: html}}})
  data/uw-rents.json, data/forecast.json, data/housing-target.json

Writes:
  data/months.json   each month's filings, stories and featured project. The feed only
                     goes back a year, so a month is saved here and stops changing
                     FREEZE_DAYS after it ends (unless the city's report arrives late).
  data/month.json    the newest month, for the card on Latest
  month/index.html, month/<YYYY-MM>/index.html, month/<YYYY-MM>/newsletter.html

A month gets a page when the city's report is in, or on the 20th of the next month
without it. Homes permitted and cleared in a missing month are worked out from the
next report's year-to-date totals. Homes in review can't be, so the line is dotted.
Every sentence with nothing behind it is left out."""
import calendar
import datetime
import glob
import hashlib
import io
import json
import os
import re
import shutil
import sys

import branding
import pages
import project_facts as F
from latest import curly, num

ROOT = os.path.dirname(os.path.abspath(__file__))
INBOX = os.path.join("permit-reports", "monthly")
REPORTS = os.path.join("data", "month-reports.json")
SAVED = os.path.join("data", "months.json")
NEWEST = os.path.join("data", "month.json")
DIR = "month"
IMAGES = "cards"
READER = 1          # bump when read_report changes, so every report is read again
DRAWING = "1"       # bump when the pictures change
FREEZE_DAYS = 75
WAIT_DAY = 20       # the day of the next month a page goes up without the city's report
WINDOW = 12         # months a chart looks back
MONTHS = list(calendar.month_name)[1:]
SHORT = list(calendar.month_abbr)[1:]
ROWS = {"Single-Family Residences": "houses", "Duplex Units": "duplex", "Multi-Family Residences": "multi", "Changes of Use": "conversions", "Totals": "total"}
NAME = "This month in housing"
STORY = re.compile(r"hous|home|apartment|duplex|multifamily|condo|infill|residential|affordable|permit|zoning", re.I)
comma, plural = F.comma, F.plural


def e(text):
    return F.e(curly(str(text)) if text else text)


def load(root, path, default):
    try:
        with open(os.path.join(root, path), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def dump(root, path, data):
    os.makedirs(os.path.dirname(os.path.join(root, path)), exist_ok=True)
    pages.write_if_changed(os.path.join(root, path), json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def shift(m, n):
    y, k = divmod(int(m[:4]) * 12 + int(m[5:]) - 1 + n, 12)
    return f"{y}-{k + 1:02d}"


def end_of(m):
    y, k = int(m[:4]), int(m[5:])
    return datetime.date(y, k, calendar.monthrange(y, k)[1])


name_of = lambda m: MONTHS[int(m[5:]) - 1]
label_of = lambda m: f"{name_of(m)} {m[:4]}"
homes = lambda n: f"{num(n)} {'home' if n == 1 else 'homes'}"
day_of = lambda iso: F.ap_date(iso).rsplit(",", 1)[0]


# ---------------------------------------------------------------------------
# Reading the city's report
# ---------------------------------------------------------------------------

def ints(text):
    return [int(x.replace(",", "")) for x in re.findall(r"(?<![\d.$])\d[\d,]*(?![\d.])", text)]


def table(lines):
    """{houses: [numbers], ...} from a table whose rows are the building types."""
    out = {}
    for line in lines:
        plain = line.replace("*", "")
        for label, key in ROWS.items():
            if plain.startswith(label):
                out.setdefault(key, ints(plain[len(label):]))
    return out


def ranked(lines, dated):
    """The rows of a top-10 list with homes in them: address and title still run together."""
    out = []
    for line in lines:
        m = re.match(r"^\d{1,2} ([123]) (.+?) (\d+|-) (" + dated + r") \$", line)
        if m and m[3] != "-" and int(m[3]):
            out.append({"text": m[2].replace("*", "").strip(), "homes": int(m[3]), "when": m[4], "approved": "*" in m[2]})
    return out


squash = lambda s: re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def name_rows(rows, sheets):
    """Splits "1175 W Summit Kendall Yards Podium" using the spreadsheets attached to the report."""
    for r in rows:
        text = squash(r["text"])
        hit = max((s for s in sheets if len(squash(s["title"])) > 5 and text.endswith(squash(s["title"]))),
                  key=lambda s: len(s["title"]), default=None)
        if hit:
            r["title"] = hit["title"]
            r["permits"] = hit["permits"].split(";")
    return rows


def read_text(texts, sheets=()):
    """The report's figures from its pages' text. A table that isn't there is left out."""
    out = {}
    everything = "\n".join(texts)
    for text in texts:
        lines = [x.strip() for x in text.splitlines()]
        head = " ".join(lines[:4])
        if "CO Housing" in text and "YTD" in text and "Goal" not in text and "2046" not in text:
            for key, n in table(lines).items():
                if len(n) == 4:                  # permitted, cleared; then both for the year
                    out.setdefault("permitted", {})[key] = n[0]
                    out.setdefault("cleared", {})[key] = n[1]
                    out.setdefault("permittedYear", {})[key] = n[2]
                    out.setdefault("clearedYear", {})[key] = n[3]
                elif len(n) == 5:                # certificates only (March 2026's layout)
                    out.setdefault("cleared", {})[key] = n[1]
                    out.setdefault("clearedYear", {})[key] = n[3]
        if "Currently in Plan Review" in text:
            m = re.search(r"^TOTALS ([\d,]+) ([\d,]+)$", text, re.M)
            if m:
                out["review"] = int(m[2].replace(",", ""))
            m = re.search(r"^All Residential Types ([\d,]+) ([\d,]+)$", text, re.M)
            if m:
                out["proposed"] = int(m[2].replace(",", ""))
        if "Council District Information" in head:
            rows = re.findall(r"^District ([123]) [\d,]+ [\d,]+ ([\d,]+) ", text, re.M)
            total = re.search(r"^Totals [\d,]+ [\d,]+ ([\d,]+) ", text, re.M)
            found = {d: int(n.replace(",", "")) for d, n in rows}
            if len(found) == 3 and total and sum(found.values()) == int(total[1].replace(",", "")):
                out["districts"] = found
        if head.startswith("Largest Projects Issued"):
            out["issued"] = name_rows(ranked(lines, "[A-Z][a-z]{2}"), sheets)
        if head.startswith("Largest Projects in Plan Review"):
            out["queue"] = name_rows(ranked(lines, r"\d{1,2}/\d{1,2}/\d{4}"), sheets)
    # The highlights' own count for the month. In some reports the table's month column is stale.
    m = re.search(r"([\d,]+) new housing units", everything)
    if m and re.search(r"(Permitted|Issued Permits for) " + re.escape(m[0]), everything):
        out["said"] = int(m[1].replace(",", ""))
    fire = {}
    if re.search(r"Old Trails", everything, re.I):
        for key, pattern in (("filed", r"(\d+) (?:H|h)ousing [Uu]nits (?:applied for|opened so far)"),
                             ("permitted", r"housing units applied for, (\d+) issued"),
                             ("month", r"[Aa]nother (\d+) single.family rebuilds were issued"),
                             ("finished", r"^(\d+) Complete\b"),
                             ("demos", r"^Total Opened ([\d,]+)$"),
                             ("cleared", r"(\d+) demolitions having been completed")):
            m = re.search(pattern, everything, re.M)
            if m:
                fire[key] = int(m[1].replace(",", ""))
        if "filed" in fire and "permitted" in fire and fire["permitted"] <= fire["filed"]:
            out["fire"] = fire
    return out


def read_reports(root=ROOT, problems=None):
    """Reads each report that's new or changed into data/month-reports.json."""
    import pdfplumber
    import permit_reports
    problems = problems if problems is not None else []
    saved = load(root, REPORTS, {})
    changed = 0
    for path in sorted(glob.glob(os.path.join(root, INBOX, "*.pdf"))):
        file = os.path.basename(path)
        month = re.search(r"\d{4}-\d{2}", file)
        if not month:
            continue
        blob = open(path, "rb").read()
        mark = f"{hashlib.sha1(blob).hexdigest()[:12]}:v{READER}"
        if saved.get(month[0], {}).get("mark") == mark:
            continue
        try:
            with pdfplumber.open(io.BytesIO(blob)) as pdf:
                texts = [p.extract_text() or "" for p in pdf.pages]
            try:
                sheets = [s for s in permit_reports.monthly_tables(blob) if s["title"]]
            except Exception:
                sheets = []
            got = read_text(texts, sheets)
        except Exception as err:
            problems.append(f"{file}: could not read it for This month in housing ({err}).")
            continue
        missing = [k for k in ("review", "clearedYear", "districts", "queue", "issued") if not got.get(k)]
        if missing:
            problems.append(f"{file}: This month in housing found no {', '.join(missing)} in it, so that part is left out.")
        saved[month[0]] = {"mark": mark, "file": file, **got}
        changed += 1
    if changed:
        dump(root, REPORTS, dict(sorted(saved.items())))
        print(f"This month in housing: read {changed} city report(s).")
    return saved


# ---------------------------------------------------------------------------
# The numbers
# ---------------------------------------------------------------------------

def series(reports, totals):
    """{month: {permitted, permittedYear, cleared, clearedYear, review, proposed}},
    with missing months' permits and move-ins worked out from the year-to-date totals."""
    out = {}
    for m, r in reports.items():
        ytd = ((totals.get(m) or {}).get("permitted") or {}).get(m[:4], {}).get("Totals")
        out[m] = {"permittedYear": ytd or (r.get("permittedYear") or {}).get("total"),
                  "clearedYear": (r.get("clearedYear") or {}).get("total"),
                  "saidPermitted": r.get("said") or (r.get("permitted") or {}).get("total"),
                  "saidCleared": (r.get("cleared") or {}).get("total"),
                  "review": r.get("review"), "proposed": r.get("proposed")}
    for kind in ("permitted", "cleared"):
        year, said = kind + "Year", "said" + kind.capitalize()
        for m in sorted(reports, reverse=True):      # back through one missing month at a time
            before = shift(m, -1)
            if before not in out and before[:4] == m[:4] or before in out and out[before].get(year) is None and before[:4] == m[:4]:
                n = out[m].get(said)
                if out[m].get(year) is not None and n is not None and out[m][year] >= n:
                    out.setdefault(before, {"derived": True})[year] = out[m][year] - n
        for m, x in out.items():
            prev = 0 if m.endswith("-01") else (out.get(shift(m, -1)) or {}).get(year)
            gap = x[year] - prev if x.get(year) is not None and prev is not None else None
            n = x.get(said)
            # The report's own count, unless its year-to-date totals say something else entirely.
            x[kind] = n if n is not None and (gap is None or gap < 0 or abs(gap - n) <= max(3, .05 * gap)) else gap if gap is None or gap >= 0 else None
    return dict(sorted(out.items()))


def share(x):
    """0.34 -> "a third"; None when no plain fraction is close."""
    for v, w in ((.25, "a quarter"), (1 / 3, "a third"), (.5, "half"), (2 / 3, "two-thirds"), (.75, "three-quarters")):
        if abs(x - v) <= .025:
            return w
    return None


def find(row, projects):
    """Our project for a row of the city's list, by permit number, name, then address."""
    stems = {x[:8] for x in row.get("permits") or []}
    text, title = squash(row["text"]), squash(row.get("title"))
    street = re.match(r"^(\d+)(?:-\d+)? (?:[NSEW] )?(\w+)", row["text"])
    best, top = None, 0
    for p in projects:
        n = squash(p.get("name"))
        score = 0
        if stems & {str(x)[:8] for x in p.get("permitNumbers") or []}:
            score += 4
        if len(n) > 5 and (n == title or text.endswith(n)):
            score += 3
        if street and re.search(rf"\b{street[1]} (?:[NSEW] )?{re.escape(street[2])}\b", p.get("address") or "", re.I):
            score += 3
        if score and p.get("units") == row["homes"]:
            score += 1
        if score and p.get("status") == "Stalled":
            score -= 1
        if score > top:
            best, top = p, score
    return best


def title_of(row, p):
    return p["name"] if p else row.get("title") or re.sub(r"^\d[\d-]* (?:[NSEW] )?\w+ (?:(?:St|Ave|Dr|Rd|Blvd|Way|Ln|Ct|Pl)\b )?", "", row["text"])


def first_day(p):
    """When a project first came to the city: its earliest pre-development or building permit filing."""
    days = [x.get("opened") for x in p.get("permits") or [] if re.search(r"(PDEV|BLDC|BLDR)$", x.get("id") or "") and x.get("opened")]
    return min(days, default="")


STEP = {"predev": "First meeting with the city", "filed": "Permit filed", "issued": "Permit issued", "finished": "Finished",
        "plat": "Final plat recorded", "council": "Tax break approved by City Council"}
RANK = ["predev", "filed", "plat", "council", "issued", "finished"]


def steps(feed, m, by_id):
    """What happened to each project in the month: one line each. Home-count posts are
    ignored (they can flip back and forth), and a finish or permit that didn't hold is too."""
    found = {}
    for x in feed.get("posts") or []:
        p = by_id.get(x.get("project"))
        if not p or x["kind"] not in STEP or x["date"][:7] != m:
            continue
        if x["kind"] == "finished" and p.get("status") != "Complete":
            continue
        found.setdefault(p["id"], {}).setdefault(x["kind"], x["date"])
    out = []
    for pid, kinds in found.items():
        new = first_day(by_id[pid])[:7] == m and ("predev" in kinds or "filed" in kinds)
        kind = max(kinds, key=RANK.index)
        out.append({"project": pid, "new": new, "kind": kind, "date": kinds[kind]})
    return sorted(out, key=lambda s: (-pages.units_of(by_id[s["project"]]), s["project"]))


def stories(feed, m, by_id):
    """Up to three of the month's news stories, about housing by their own headlines."""
    seen, out = set(), []
    for x in feed.get("posts") or []:
        if x["kind"] == "news" and x["date"][:7] == m and STORY.search(x.get("headline") or "") and x["url"] not in seen:
            seen.add(x["url"])
            size = sum(pages.units_of(by_id[i]) for i in x.get("projects") or [] if i in by_id)
            out.append((bool(x.get("roundup")), -size, {"headline": re.sub(r"^the dirt:\s*", "", x["headline"], flags=re.I),
                        "link": x.get("link") or x["url"], "outlet": x.get("outlet") or "", "date": x["date"]}))
    return [s for _, _, s in sorted(out, key=lambda t: t[:2])][:3]


def votes(feed, m):
    """The three biggest tax breaks City Council approved in a month, in date order."""
    got = sorted((x for x in feed.get("posts") or [] if x["kind"] == "council" and x["date"][:7] == m), key=lambda x: -(x.get("homes") or 0))
    return sorted(({"date": x["date"], "project": x["project"], "text": x["text"]} for x in got[:3]), key=lambda x: x["date"])


def feature(report, happened, by_id, projects, recent):
    """The one to know: the biggest project waiting for a permit (or, with no report, the
    biggest that moved), skipping the last two months' picks."""
    if report.get("queue"):
        for row in sorted(report["queue"], key=lambda r: -r["homes"]):
            p = None if row["approved"] else find(row, projects)
            if p and p["id"] not in recent and p.get("description"):
                return {"project": p["id"], "homes": row["homes"], "filed": iso(row["when"])}
    for s in happened:
        p = by_id[s["project"]]
        if p["id"] not in recent and p.get("description") and pages.units_of(p) >= 4:
            return {"project": p["id"], "kind": s["kind"], "date": s["date"]}
    return None


def iso(us):
    m, d, y = us.split("/")
    return f"{y}-{int(m):02d}-{int(d):02d}"


def rents(uw, m):
    """The newest quarterly rent survey as of the month."""
    qs = [(v.get("observed") or "", k, v) for k, v in (uw.get("history") or {}).items() if (v.get("groups") or {}).get("all")]
    qs = [q for q in qs if q[0] and q[0] <= end_of(m).isoformat() and q[0][:7] >= shift(m, -5)]
    if not qs:
        return None
    _, quarter, v = max(qs)
    g = v["groups"]["all"]
    if not g.get("rent") or g.get("growth") is None:
        return None
    return {"quarter": quarter, "rent": g["rent"], "growth": g["growth"], "vacancy": g.get("vacancy"), "vacancyChange": g.get("vacancyChange")}


def editions(root, today):
    """Every month's facts, oldest first; saves the parts the feed will forget."""
    data = load(root, "projects.json", {})
    projects = data.get("projects") or []
    by_id = {p["id"]: p for p in projects}
    reports = load(root, REPORTS, {})
    totals = (load(root, os.path.join("data", "housing-totals.json"), {}) or {}).get("reports") or {}
    feed = load(root, os.path.join("data", "latest.json"), {})
    uw = load(root, os.path.join("data", "uw-rents.json"), {})
    forecast = load(root, os.path.join("data", "forecast.json"), {})
    words = load(root, os.path.join("data", "page-text.json"), {}).get("month") or {}
    saved = load(root, SAVED, {})
    line = series(reports, totals)
    if not line or not today:
        return []
    last = shift(today[:7], -1)
    if last not in line and int(today[8:10]) < WAIT_DAY:
        last = shift(last, -1)
    months, m = [], min(reports)
    while m <= max(last, max(reports)):
        months.append(m)
        m = shift(m, 1)
    out, recent = [], []
    for m in months:
        r, old = reports.get(m) or {}, saved.get(m)
        open_ = (datetime.date.fromisoformat(today) - end_of(m)).days <= FREEZE_DAYS
        if not old or open_ or old.get("mark") != r.get("mark"):
            happened = steps(feed, m, by_id)
            if old and not open_:                 # the report came late: keep what the feed has forgotten
                happened = old["steps"]
            site = {"mark": r.get("mark"), "steps": happened,
                    "stories": old["stories"] if old and not open_ else stories(feed, m, by_id),
                    "one": feature(r, [s for s in happened if s["project"] in by_id], by_id, projects, recent[-2:]),
                    "after": old["after"] if old and not open_ else votes(feed, shift(m, 1))}
            quarter = (forecast.get("quarters") or [None])[0]
            if open_ and quarter and quarter["quarter"] >= f"{today[:4]}-Q{(int(today[5:7]) + 2) // 3}":
                site["forecast"] = {"quarter": quarter["quarter"], "homes": quarter["mean"]}
            elif old and old.get("forecast"):
                site["forecast"] = old["forecast"]
            saved[m] = site
        s = saved[m]
        recent.append((s.get("one") or {}).get("project"))
        out.append({"month": m, "report": r, "line": {k: v for k, v in line.items() if shift(m, -WINDOW) < k <= m}, "site": s,
                    "rents": rents(uw, m), "lastYear": (((totals.get(m) or {}).get("permitted") or {}).get(str(int(m[:4]) - 1)) or {}).get("Totals"),
                    "words": words.get(m) or {}, "projects": projects, "by_id": by_id})
    dump(root, SAVED, saved)
    target = load(root, os.path.join("data", "housing-target.json"), {})
    # Homes a year the plan calls for: the same sum as Stats (stats.js targetSection).
    pace = round(target["units"] / (target["to"] - target["from"])) if target.get("units") else None
    for x in out:
        x["pace"] = pace
        x.update(told(x))
    return out


# ---------------------------------------------------------------------------
# The sentences
# ---------------------------------------------------------------------------

def told(x):
    """The headline and the line under it. Anthony's own headline wins."""
    m, now, line = x["month"], x["line"].get(x["month"]) or {}, x["line"]
    n, cleared, review = now.get("permitted"), now.get("cleared"), now.get("review")
    past = [v["permitted"] for k, v in line.items() if k < m and v.get("permitted") is not None]
    queue = [v["review"] for k, v in line.items() if v.get("review") is not None]
    span = "this year" if all(k[:4] == m[:4] for k, v in line.items() if v.get("review") is not None) else "over the past year"
    title, dek = "", ""
    if n is None:                             # no city report, and none since to work it out from
        filed = [s for s in x["site"]["steps"] if s["kind"] == "filed" and s["project"] in x["by_id"]]
        total = sum(pages.units_of(x["by_id"][s["project"]]) for s in filed)
        if total:
            title = f"Developers file for permits on {comma(total) if total > 9 else num(total)} homes"
            dek = f"{num(len(filed)).capitalize()} {'project' if len(filed) == 1 else 'projects'} with <b>{homes(total)}</b> filed for building permits in {name_of(m)}. "
        else:
            title = f"A quiet {name_of(m)} for new housing"
        dek += "The city’s monthly report isn’t in yet, so this covers projects on the map, not every house."
    else:
        if len(past) >= 3 and n > max(past) and n >= 1.5 * sum(past) / len(past):
            title = f"Spokane permits {comma(n)} homes, the most of any month {'this year' if min(line)[:4] == m[:4] else 'in a year'}"
        elif review is not None and len(queue) >= 4 and review == min(queue):
            title = "The line for building permits is getting shorter"
        elif review is not None and len(queue) >= 4 and review == max(queue):
            title = "The line for building permits keeps getting longer"
        else:
            title = f"Spokane permits {comma(n)} homes in {name_of(m)}"
        dek = f"Spokane permitted {homes(n)} in {name_of(m)}"
        dek += f" and cleared {comma(cleared) if cleared > 9 else num(cleared)} for move-in." if cleared is not None else "."
        if review is not None:
            dek += f" That leaves <b>{comma(review)} homes</b> waiting in permit review"
            word = "fewest" if review == min(queue) else "most" if review == max(queue) else ""
            dek += f", the {word} in the {num(len(queue))} city reports collected {span}." if word and len(queue) >= 4 else "."
    return {"title": x["words"].get("title") or title, "autoTitle": title, "dek": dek}


def prior_review(x, key="review"):
    """The last report before this one that had the number: (month, n)."""
    had = [(k, v[key]) for k, v in x["line"].items() if k < x["month"] and v.get(key) is not None]
    return had[-1] if had else None


def big_picture(x):
    now, m = x["line"].get(x["month"]) or {}, x["month"]
    ytd, out = now.get("permittedYear"), []
    if ytd is None:
        return ""
    k = int(m[5:])
    first = f"{'In January' if k == 1 else 'Through ' + name_of(m)}, the city has permitted <b>{homes(ytd)}</b>" if k > 1 else f"The city permitted <b>{homes(ytd)}</b> in January"
    if x["lastYear"]:
        change = round(100 * (ytd - x["lastYear"]) / x["lastYear"])
        same = f"the same {num(k)} months of {int(m[:4]) - 1}" if k > 1 else f"January {int(m[:4]) - 1}"
        first += f", {'up' if change > 0 else 'down'} {abs(change)}% from {same}" if change else f", about the same as {same}"
    out.append(first + ".")
    if x["pace"]:
        out.append(f"That already beats the roughly {comma(x['pace'])} a year that the city’s own growth plan calls for." if ytd >= x["pace"]
                   else f"The city’s own growth plan calls for about {comma(x['pace'])} a year, or {comma(round(x['pace'] * k / 12))} by this point." )
    before = prior_review(x)
    if now.get("review") is not None and before and abs(now["review"] - before[1]) >= .05 * before[1]:
        out.append("Homes are leaving the line faster than new ones are joining it." if now["review"] < before[1]
                   else "New homes are joining the line faster than others are leaving it.")
    return " ".join(out)


def mix(x):
    """What the month's permits were: apartments, houses and the rest. Only when the table agrees with the month's count."""
    t = x["report"].get("permitted") or {}
    n = (x["line"].get(x["month"]) or {}).get("permitted")
    parts = [t.get(k) for k in ("multi", "houses", "duplex", "conversions")]
    if n is None or None in parts or sum(parts) != n or n == 0:
        return ""
    said = [(parts[0], "in buildings with three or more homes"), (parts[1], "house" if parts[1] == 1 else "houses"),
            (parts[2], "in duplexes"), (parts[3], "added inside existing buildings")]
    said = [f"{comma(v) if v > 9 else num(v)} {w}" for v, w in said if v]
    return f"{name_of(x['month'])}’s permits: {F.oxford(said)}." if len(said) > 1 else ""


def permits_head(x):
    pts = {k: v["permitted"] for k, v in x["line"].items() if v.get("permitted") is not None and k[:4] == x["month"][:4]}
    ytd = (x["line"].get(x["month"]) or {}).get("permittedYear")
    top = sorted(pts, key=lambda k: -pts[k])
    if len(pts) >= 6 and ytd and .48 <= (pts[top[0]] + pts[top[1]]) / ytd <= .6:
        return "Two months account for half the year", set(top[:2])
    return f"{name_of(top[0])} is the biggest month so far", {top[0]}


def review_head(x):
    pts = [(k, v["review"]) for k, v in x["line"].items() if v.get("review") is not None]
    end, (peak, high), (dip, low) = pts[-1], max(pts, key=lambda p: p[1]), min(pts, key=lambda p: p[1])
    drop, rise = 1 - end[1] / high, end[1] / low - 1
    if drop >= .1 and drop >= rise:
        return f"The line has shrunk by {share(drop) or f'{round(100 * drop)}%'} since {name_of(peak)}"
    if rise >= .1:
        return f"The line has grown by {share(rise) or f'{round(100 * rise)}%'} since {name_of(dip)}"
    return "The line for permits is holding steady"


def one_text(x):
    """(project, sentences) for the one to know."""
    one = x["site"].get("one")
    p = x["by_id"].get((one or {}).get("project"))
    if not p:
        return None
    out = []
    review = (x["line"].get(x["month"]) or {}).get("review")
    if one.get("homes") and review and one["homes"] / review >= .15:
        part = share(one["homes"] / review)
        out.append(f"This one project holds {'about ' + part if part else f'{round(100 * one["homes"] / review)}%'} of all the homes waiting for a permit.")
    # The first two sentences: the project's own page has the rest.
    out.append(e(" ".join(re.split(r"(?<=[.])\s+(?=[A-Z])", p["description"].strip())[:2]).rstrip(".")) + ".")
    who = next((f["value"] for f in p.get("fields") or [] if f.get("label") == "Developer" and f.get("value")), "")
    when = f"filed for a permit {F.ap_date(one['filed']) if one['filed'][:4] != x['month'][:4] else day_of(one['filed'])}" if one.get("filed") else ""
    if who and when:
        out.append(f"{e(F.oxford([t.strip() for t in who.split('/') if t.strip()]))} {when}.")
    elif when:
        out.append(f"Its permit was filed {when.split('permit ', 1)[1]}.")
    elif one.get("kind"):
        out.append(f"{STEP[one['kind']]} {day_of(one['date'])}.")
    return p, out


def fire_text(x):
    f = x["report"].get("fire")
    if not f:
        return None
    t = x["report"].get("permitted") or {}
    # Only when the table's month column is the month's: some reports carry an old one.
    built = t.get("houses") if t.get("total") == (x["line"].get(x["month"]) or {}).get("permitted") else None
    out = []
    if f.get("month") and built and f["month"] <= built:
        lead = "More than half" if f["month"] / built > .5 else "Half" if f["month"] / built == .5 else ""
        out.append(f"{lead} of the houses permitted in {name_of(x['month'])}, <b>{f['month']} of {built}</b>, replace ones lost in the fire." if lead
                   else f"<b>{f['month']} of the {built}</b> houses permitted in {name_of(x['month'])} replace ones lost in the fire.")
    done = f.get("finished")
    end = " None is finished yet." if done == 0 else f" {num(done).capitalize()} {'is' if done == 1 else 'are'} finished." if done else ""
    out.append(f"So far {homes(f['permitted'])} {'has a permit' if f['permitted'] == 1 else 'have permits'} to rebuild.{end}")
    return out


def rent_text(x):
    r = x["rents"]
    if not r:
        return None
    season = {"1": "winter", "2": "spring", "3": "summer", "4": "fall"}[r["quarter"][-1]]
    g = r["growth"]
    move = f"up {abs(100 * g):.1f}% in a year" if g >= .0005 else f"down {abs(100 * g):.1f}% in a year" if g <= -.0005 else "the same as a year earlier"
    text = f"The average apartment in Spokane County rented for <b>${comma(r['rent'])}</b> a month in the {season}, {move}."
    if r.get("vacancy") is not None:
        c = r.get("vacancyChange")
        tail = "" if c is None else ", the same as the year before" if abs(c) < .0005 else f", {'a little ' if abs(c) < .005 else ''}{'more' if c > 0 else 'less'} than the year before"
        text += f" About {100 * r['vacancy']:.1f}% sat empty{tail}."
    return text


def ahead(x, link=lambda p, t: t):
    """Coming up, and what has happened since: [(key for his own words, when, html)]."""
    out = []
    for a in x["site"].get("after") or []:
        p = x["by_id"].get(a["project"])
        text = e(a["text"])
        if p:
            text = text.replace(e(p["name"]), link(p, e(p["name"])), 1)
        key = f"next-{a['project']}-{a['date']}"
        again = sum(k.startswith(key) for k, _, _ in out)      # two votes on one project in a day
        out.append((f"{key}-{again + 1}" if again else key, day_of(a["date"]), text))
    f = x["site"].get("forecast")
    if f and f["homes"]:
        y, q = f["quarter"].split("-Q")
        a, b = MONTHS[3 * int(q) - 3], MONTHS[3 * int(q) - 1]
        out.append(("next-forecast", f"{ {'1': 'Early', '2': 'Spring', '3': 'Summer', '4': 'Late'}[q] } {y}",
                    f"About {comma(round(f['homes'], -1))} homes are likely to open from {a} to {b}, by {link(None, 'this site’s forecast')}."))
    return out


def listed(x):
    """(new, moved): the month's steps with today's project facts beside them."""
    rows = [(x["by_id"][s["project"]], s) for s in x["site"]["steps"] if s["project"] in x["by_id"]]
    return [r for r in rows if r[1]["new"]], [r for r in rows if not r[1]["new"]]


def said(s):
    """A project that filed something before this month can't be having its first meeting."""
    return "Met with the city" if s["kind"] == "predev" and not s["new"] else STEP[s["kind"]]


def step_line(p, s):
    text = f"{said(s)} {day_of(s['date'])}."
    d = p.get("description") or ""
    return text + (f" {e(d.rstrip('.'))}." if s["new"] and 0 < len(d) <= 110 else "")


def new_lead(rows):
    total, top = sum(pages.units_of(p) for p, _ in rows), max(pages.units_of(p) for p, _ in rows)
    if not total:
        return ""
    many = f"{num(len(rows)).capitalize()} {'project' if len(rows) == 1 else 'projects'} with {homes(total)}"
    if len(rows) > 1 and top <= 6:
        return f"A quiet month: {many[0].lower() + many[1:]}, none bigger than {({6: 'a sixplex', 5: 'a fiveplex', 4: 'a fourplex', 3: 'a triplex'}).get(top, 'a duplex')}."
    return many + "."


# ---------------------------------------------------------------------------
# Anthony's own words. Every heading and paragraph carries a key (data-edit); what he
# saves with "Edit text" on the page (text-editor.js) wins over the automatic words,
# on the page, in the newsletter and in the pictures.
# ---------------------------------------------------------------------------

def words(x, key, auto):
    mine = (x["words"].get("text") or {}).get(key)
    if not mine:
        return auto
    x.setdefault("autos", {})[key] = auto
    return mine


def ed(x, tag, key, auto, cls=""):
    return f'<{tag}{f" class=\"{cls}\"" if cls else ""} data-edit="{e(key)}">{words(x, key, auto)}</{tag}>'


def autos(x):
    """The automatic words he has replaced, for "Back to automatic" (month.js)."""
    text = json.dumps(x.get("autos") or {}, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")
    return f'<script type="application/json" id="month-auto">{text}</script>'


# ---------------------------------------------------------------------------
# The pictures
# ---------------------------------------------------------------------------

def frame_months(x):
    ks = [k for k, v in x["line"].items() if v.get("permitted") is not None or v.get("review") is not None]
    out, m = [], min(ks)
    while m <= x["month"]:
        out.append(m)
        m = shift(m, 1)
    return out


def axis(ms, X, h):
    return "".join(f'<text x="{X(i):.1f}" y="{h - 5}" text-anchor="middle" class="mc__ax">{SHORT[int(m[5:]) - 1]}</text>' for i, m in enumerate(ms))


def permits_svg(x, w=330, h=190, hot=()):
    ms = frame_months(x)
    vals = [(x["line"].get(m) or {}).get("permitted") for m in ms]
    base, top, cw, high = h - 22, 26, w / len(ms), max(v or 0 for v in vals) or 1
    X = lambda i: (i + .5) * cw
    body = []
    for i, v in enumerate(vals):
        if v is None:
            continue
        bh, on = (base - top) * v / high, ms[i] in hot
        body.append(f'<rect x="{i * cw + 3:.1f}" y="{base - bh:.1f}" width="{cw - 6:.1f}" height="{bh:.1f}" class="{"mc__hot" if on else "mc__bar"}"/>'
                    f'<text x="{X(i):.1f}" y="{base - bh - 6:.1f}" text-anchor="middle"{" class=\"mc__on\"" if on else ""}>{comma(v)}</text>')
    said = "; ".join(f"{label_of(m)}, {comma(v)}" for m, v in zip(ms, vals) if v is not None)
    return (f'<svg class="mc" viewBox="0 0 {w} {h}" role="img" aria-label="Homes permitted by month: {said}.">'
            f'{"".join(body)}<line x1="0" x2="{w}" y1="{base}" y2="{base}" class="mc__base"/>{axis(ms, X, h)}</svg>')


def review_svg(x, w=330, h=190):
    ms = frame_months(x)
    pts = [(i, x["line"][m]["review"]) for i, m in enumerate(ms) if (x["line"].get(m) or {}).get("review") is not None]
    base, top, cw, high = h - 22, 26, w / len(ms), max(v for _, v in pts) * 1.02
    X, Y = lambda i: (i + .5) * cw, lambda v: base - (base - top) * v / high
    step = next(s for s in (50, 100, 200, 300, 500, 1000, 2000) if high / s <= 3.4)
    body = [f'<line x1="0" x2="{w}" y1="{Y(g):.1f}" y2="{Y(g):.1f}" class="mc__grid"/><text x="0" y="{Y(g) - 4:.1f}" class="mc__ax">{comma(g)}</text>'
            for g in range(step, int(high * .9), step)]
    for (i, v), (j, u) in zip(pts, pts[1:]):
        body.append(f'<line x1="{X(i):.1f}" y1="{Y(v):.1f}" x2="{X(j):.1f}" y2="{Y(u):.1f}" class="mc__line{" mc__line--gap" if j - i > 1 else ""}"/>')
    peak = max(pts, key=lambda p: p[1])
    for i, v in pts:
        body.append(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="4" class="mc__dot"/>')
        if (i, v) in (peak, pts[-1]):
            body.append(f'<text x="{X(i):.1f}" y="{Y(v) - 11:.1f}" text-anchor="middle" class="mc__on">{comma(v)}</text>')
    said = "; ".join(f"{label_of(ms[i])}, {comma(v)}" for i, v in pts)
    return (f'<svg class="mc" viewBox="0 0 {w} {h}" role="img" aria-label="Homes in permit review, by city report: {said}.">'
            f'{"".join(body)}<line x1="0" x2="{w}" y1="{base}" y2="{base}" class="mc__base"/>{axis(ms, X, h)}</svg>')


def city_outline(root):
    rings = [r for f in load(root, "boundaries.geojson", {"features": []})["features"] if f["properties"].get("kind") == "district"
             for r in pages.rings_of(f["geometry"])]
    return {"type": "Polygon", "coordinates": rings} if rings else None


def spots(rows):
    return [pages.dot(p, n if len(rows) > 1 else None) for n, p in enumerate(rows, 1) if pages.placed(p)]


def pictures(x, outline):
    """{name: (html, width, height)}: the newsletter's two pictures and the link preview."""
    def card(title, sub, body, w):
        return (f'<div class="mcard" id="card" style="width:{w}px"><b>{title}</b><p>{sub}</p>{body}'
                f'<small>Spokane in Progress · Source: City of Spokane</small></div>')
    out, line = {}, x["line"].get(x["month"]) or {}
    if charted(x) and line.get("review") is not None:
        out["line"] = card(plain(words(x, "chart-review", review_head(x))), "Homes in permit review at the time of each city report", review_svg(x, 500, 250), 550)
    new = [p for p, _ in listed(x)[0]][:9]
    if spots(new):
        total = sum(pages.units_of(p) for p in new)
        out["new"] = card(f"{num(len(new)).capitalize()} new {'project' if len(new) == 1 else 'projects'}" + (f", {homes(total)}" if total else ""),
                          f"New on the map in {label_of(x['month'])}", pages.svg_map(spots(new), "", outline, 500, 330), 550)
    tiles = "".join(f"<div><b>{n}</b><span>{w}</span></div>" for n, w, _ in figures(x)[:3])
    out["share"] = (f'<div class="mshare" id="card"><p>{NAME} · {label_of(x["month"])}</p><h1>{e(x["title"])}</h1>'
                    f'<div>{tiles}</div><small>Spokane in Progress</small></div>')
    return out


def image_name(x, key, html_):
    mark = hashlib.sha1("|".join([DRAWING, branding.FINGERPRINT, html_, css()]).encode()).hexdigest()[:8]
    return f"month-{x['month']}-{key}-{mark}.jpg"


def css():
    return open(os.path.join(ROOT, "month.css"), encoding="utf-8").read()


def jobs(root=ROOT, today=None):
    outline = city_outline(root)
    return [(html_, image_name(x, key, html_)) for x in editions(root, today or built(root)) for key, html_ in pictures(x, outline).items()]


def missing(root=ROOT):
    return [j for j in jobs(root) if not os.path.exists(os.path.join(root, IMAGES, j[1]))]


def draw(root=ROOT, redraw_all=False):
    every = jobs(root)
    todo = [j for j in every if redraw_all or not os.path.exists(os.path.join(root, IMAGES, j[1]))]
    if todo:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        from make_site_card import font_faces
        from playwright.sync_api import sync_playwright
        style = font_faces() + "".join(open(os.path.join(ROOT, f), encoding="utf-8").read() for f in ("brand.css", "page.css")) + css()
        os.makedirs(os.path.join(root, IMAGES), exist_ok=True)
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            for html_, name in todo:
                pg = b.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1 if "-share-" in name else 2)
                pg.set_content(f'<!doctype html><meta charset="utf-8"><style>{style} body{{margin:0;background:var(--paper)}}</style>{html_}')
                pg.evaluate("document.fonts.ready")
                pg.locator("#card").screenshot(path=os.path.join(root, IMAGES, name), type="jpeg", quality=92)
                pg.close()
            b.close()
    keep = {n for _, n in every}
    for old in glob.glob(os.path.join(root, IMAGES, "month-*.jpg")):
        if os.path.basename(old) not in keep:
            os.remove(old)
    print(f"This month in housing: {len(todo)} picture(s) drawn.")


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

def figures(x):
    """The row of numbers: [(number, what, beside it)]."""
    m, now = x["month"], x["line"].get(x["month"]) or {}
    k, out = int(m[5:]), []
    if now.get("permitted") is None:
        new, moved = listed(x)
        filed = [p for p, s in new + moved if s["kind"] == "filed"]
        proposed = [p for p, s in new if s["kind"] == "predev"]
        votes = sum(1 for _, s in new + moved if s["kind"] == "council")
        for ps, w in ((filed, "filed for permits"), (proposed, "newly proposed")):
            n = sum(pages.units_of(p) for p in ps)
            if n:
                out.append((comma(n), f"{'home' if n == 1 else 'homes'} {w}", plural(len(ps), "project", "projects")))
        if votes:
            out.append((comma(votes), f"tax {'break' if votes == 1 else 'breaks'} approved by City Council", ""))
        return out
    for key, what in (("permitted", "homes permitted"), ("cleared", "homes cleared for move-in")):
        if now.get(key) is not None:
            ytd = now.get(key + "Year")
            out.append((comma(now[key]), what, f"{m[:4]} average: {comma(round(ytd / k))} a month" if ytd and k > 1 else ""))
    for key, what in (("review", "homes in permit review"), ("proposed", "homes proposed, not yet filed")):
        if now.get(key) is not None:
            before = prior_review(x, key)
            gap = now[key] - before[1] if before else 0
            out.append((comma(now[key]), what, f"{comma(abs(gap))} {'more' if gap > 0 else 'fewer'} than in {name_of(before[0])}" if gap else ""))
    return out


def charted(x):
    return sum(1 for v in x["line"].values() if v.get("review") is not None) >= 3


def heavy(x):
    """The two ranked lists: [(name, project, homes, small print)], and the note about differing counts."""
    r, notes, out = x["report"], [], {}
    for key in ("queue", "issued"):
        rows = []
        for row in sorted(r.get(key) or [], key=lambda q: -q["homes"]):
            if key == "queue" and row["approved"]:
                continue
            p = find(row, x["projects"])
            if key == "queue":
                when = "filed " + (day_of(iso(row["when"])) if iso(row["when"])[:4] == x["month"][:4] else F.ap_date(iso(row["when"])))
            else:
                when = MONTHS[SHORT.index(row["when"])] if row["when"] in SHORT else ""
            place = (p or {}).get("neighborhoodCouncil") or (p or {}).get("neighborhood") or ""
            rows.append((title_of(row, p), p, row["homes"], ", ".join(t for t in (place, when) if t)))
        out[key] = rows[:5]
        notes += [(p["name"], pages.units_of(p)) for _, p, n, _ in out[key] if p and 0 < pages.units_of(p) < n]
    return out, list(dict.fromkeys(notes))


def bars(rows, top):
    return '<ol class="rk">' + "".join(
        f'<li><span class="rk__n">{f"<a href=\"/p/{e(p["id"])}/\">{e(t)}</a>" if p else e(t)}<small>{e(small)}</small></span>'
        f'<b>{comma(n)}</b><span class="rk__b"><i style="width:{100 * n / top:.0f}%"></i></span></li>' for t, p, n, small in rows) + "</ol>"


def section(x, key, title, body):
    return f'<section class="month__part">{ed(x, "h2", "h-" + key, title)}{body}</section>'


def note_html(note):
    return "".join(f"<p>{e(t.strip())}</p>" for t in re.split(r"\n\s*\n", note or "") if t.strip())


def project_list(x, rows, numbered):
    more = len(rows) - 9
    items = "".join(f'<li><i style="background:{F.project_css(p)}">{n if numbered and len(rows) > 1 else ""}</i><div><a href="/p/{e(p["id"])}/">{e(p["name"])}</a> '
                    f'<span>{" · ".join(t for t in (plural(pages.units_of(p), "home", "homes") if pages.units_of(p) else "", e(p.get("neighborhoodCouncil") or p.get("neighborhood") or "")) if t)}</span>'
                    f'<br>{ed(x, 'span', 'item-' + p['id'], step_line(p, s))}</div></li>' for n, (p, s) in enumerate(rows[:9], 1))
    return f'<ol class="mlist">{items}</ol>' + (f'<p class="month__note">And {num(more)} more on <a href="/latest">Latest</a>.</p>' if more > 0 else "")


def page_link(p, text):
    return f'<a href="/p/{e(p["id"])}/">{text}</a>' if p else f'<a href="/stats">{text}</a>'


def neighbors(x, all_):
    ms = [y["month"] for y in all_]
    i = ms.index(x["month"])
    a = f'<a href="/{DIR}/{ms[i - 1]}/">← {name_of(ms[i - 1])}</a>' if i else "<span></span>"
    b = f'<a href="/{DIR}/{ms[i + 1]}/">{name_of(ms[i + 1])} →</a>' if i + 1 < len(ms) else "<span></span>"
    return f'<nav class="mnav" aria-label="Other months">{a}<a href="/{DIR}/">All months</a>{b}</nav>'


def body(x, all_, outline):
    m, now, out = x["month"], x["line"].get(x["month"]) or {}, []
    x["autos"] = {}
    out.append(ed(x, "p", "dek", x["dek"], "month__dek"))
    source = ("From the city’s " + name_of(m) + " permit report and this site’s own records." if x["report"] else
              "From this site’s own records. Homes permitted and cleared are worked out from the city’s next report." if now.get("permitted") is not None else
              "From this site’s own records. The city’s numbers go in when its report arrives.")
    out.append(ed(x, "p", "by", source, "month__by"))
    out.append('<div class="mfigs">' + "".join(f'<div><b>{n}</b><span>{w.replace("move-in", "<span class=\"nowrap\">move-in</span>")}{f"<small>{s}</small>" if s else ""}</span></div>' for n, w, s in figures(x)) + "</div>")
    out.append(f'<div class="month__words" id="note"{"" if x["words"].get("note") else " hidden"}>{note_html(x["words"].get("note"))}</div>')

    text = big_picture(x)
    if text:
        extra = mix(x)
        part = ed(x, "p", "big", f"{text}{' ' + extra if extra else ''}")
        if charted(x):
            head, hot = permits_head(x)
            part += (f'<div class="mtwo"><figure>{ed(x, "h3", "chart-permits", head)}{ed(x, "p", "chart-permits-sub", "Homes permitted by month", "month__sub")}{permits_svg(x, hot=hot)}</figure>'
                     f'<figure>{ed(x, "h3", "chart-review", review_head(x))}{ed(x, "p", "chart-review-sub", "Homes in permit review at the time of each city report", "month__sub")}{review_svg(x)}</figure></div>')
            gaps = [k for k in frame_months(x) if k not in reported(x)]
            if gaps:
                names = F.oxford([name_of(k) for k in gaps])
                part += ed(x, "p", "gaps", (f'The city’s {names} {"report isn’t" if len(gaps) == 1 else "reports aren’t"} in hand. Permits for '
                         f'{"that month" if len(gaps) == 1 else "those months"} are worked out from the year-to-date totals. Homes in review can’t be, so the line is dotted.'), "month__note")
        out.append(section(x, "big", "The big picture", part))

    one = one_text(x)
    if one:
        p, lines = one
        spot = pages.svg_map([pages.dot(p)], f"Map of Spokane showing {p['name']}", outline, 200, 190) if pages.placed(p) else ""
        n = (x["site"]["one"].get("homes") or pages.units_of(p))
        out.append(section(x, "one-" + p["id"], f"One to know: {e(p['name'])}", f'<div class="mknow"><div><p class="month__tag"><i style="background:{F.project_css(p)}"></i>{e(F.stage_label(p.get("status")))}'
                           f' · <b>{plural(n, "home", "homes")}</b>{" · " + e(p.get("neighborhoodCouncil") or "") if p.get("neighborhoodCouncil") else ""}</p>'
                           f'{ed(x, "p", "one-" + p["id"], " ".join(lines))}<p><a href="/p/{e(p["id"])}/">See the full project</a></p></div><div class="mknow__map">{spot}</div></div>'))

    new, moved = listed(x)
    if new:
        dots = spots([p for p, _ in new[:9]])
        spot = pages.svg_map(dots, "Map of Spokane showing the new projects", outline, 250, 240) if dots else ""
        out.append(section(x, "new", "New on the map", f'{ed(x, "p", "new", new_lead(new)) if new_lead(new) else ""}<div class="mnew"><div>{project_list(x, new, True)}</div><div>{spot}</div></div>'))
    if moved:
        out.append(section(x, "moved", "Moving ahead", project_list(x, moved, False)))

    lists, notes = heavy(x)
    if lists.get("queue") or lists.get("issued"):
        top = max(n for rows in lists.values() for _, _, n, _ in rows)
        cols = "".join(f'<div>{ed(x, "h3", k, h)}{ed(x, "p", k + "-sub", s, "month__sub")}{bars(lists[k], top)}</div>' for k, h, s in
                       (("queue", "Biggest in line", "Homes, still in permit review"), ("issued", "Biggest permitted", f"Homes, so far in {m[:4]}")) if lists.get(k))
        differ = f" The map shows {F.oxford([f'{comma(n)} at {e(t)}' for t, n in notes])}." if notes else ""
        out.append(section(x, "heavy", "The heavyweights", f'<div class="mtwo">{cols}</div>' + ed(x, "p", "heavy", f"From the city’s lists of its 10 costliest projects, with the city’s home counts.{differ}", "month__note")))

    fire = fire_text(x)
    if fire:
        f = x["report"]["fire"]
        tiles = [(f["filed"], "homes with rebuilding permits filed"), (f["permitted"], "of those permitted")]
        if f.get("cleared") and f.get("demos"):
            tiles.append((f["cleared"], f"demolitions finished, of {comma(f['demos'])} opened"))
        out.append(section(x, "fire", "Rebuilding after the Old Trails Fire", f'{ed(x, "p", "fire", " ".join(fire))}<div class="mfigs mfigs--3">' + "".join(f"<div><b>{comma(n)}</b><span>{w}</span></div>" for n, w in tiles) + "</div>"))

    pair = ""
    d = x["report"].get("districts")
    if d and sum(d.values()) == now.get("permittedYear"):
        rows = [(f"District {k}", None, d[k], {"1": "Northeast", "2": "South", "3": "Northwest"}[k]) for k in sorted(d)]
        pair += section(x, "where", "Where it’s happening", ed(x, "p", "where", f'Homes permitted by City Council district, {"January" if m.endswith("-01") else "January to " + name_of(m)}', "month__sub") + bars(rows, max(d.values())))
    rent = rent_text(x)
    if rent:
        pair += section(x, "rent", "What renters are paying", ed(x, "p", "rent", rent) + ed(x, "p", "rent-source", "University of Washington survey, updated each quarter.", "month__note"))
    if pair:
        out.append(f'<div class="mtwo mtwo--parts">{pair}</div>')

    rows = ahead(x, page_link)
    if rows:
        out.append(section(x, "next", "Since then, and coming up" if x["site"].get("after") else "Coming up", '<dl class="mnext">' + "".join(f"<dt>{a}</dt><dd>{ed(x, 'span', k, b)}</dd>" for k, a, b in rows) + "</dl>"))
    if x["site"]["stories"]:
        out.append(section(x, "reads", "Worth reading", '<ul class="mreads">' + "".join(
            f'<li><a href="{e(s["link"])}" target="_blank" rel="noopener">{e(s["headline"])} ↗</a><span>{e(s["outlet"])}, {day_of(s["date"])}</span></li>' for s in x["site"]["stories"]) + "</ul>"))
    file = x["report"].get("file")
    out.append(ed(x, "p", "src", f'Sources: {f"<a href=\"https://github.com/spokanerising/spokane-in-progress/blob/main/permit-reports/monthly/{e(file)}\">City of Spokane, {label_of(m)} Permit Report</a> (PDF); " if file else ""}'
               f'city permit records{"; Washington Center for Real Estate Research" if rent else ""}. The city’s totals count every new home, including houses and accessory units. The main map shows projects with two or more.', "month__note month__src"))
    out.append(neighbors(x, all_))
    return "\n".join(out)


def reported(x):
    return {k for k, v in x["line"].items() if not v.get("derived")}


def newsletter(x, images, origin):
    """The month as Substack can take it: headings, words, links, lists and pictures only."""
    url = f"{origin}/{DIR}/{x['month']}/"
    link = lambda p, t: f'<a href="{origin}/p/{e(p["id"])}/">{t}</a>' if p else f'<a href="{origin}/stats">{t}</a>'
    img = lambda key, alt: f'<img src="{origin}/{IMAGES}/{images[key]}" alt="{e(alt)}">' if images.get(key) else ""
    x["autos"] = {}
    out = [ed(x, "p", "dek", x["dek"]), '<div id="note"></div>']
    if big_picture(x):
        out.append(ed(x, "h2", "h-big", "The big picture") + ed(x, "p", "big", big_picture(x)) + (img("line", f"Chart: {plain(words(x, 'chart-review', review_head(x)))}.") if charted(x) else ""))
    one = one_text(x)
    if one:
        out.append(ed(x, "h2", "h-one-" + one[0]["id"], f"One to know: {e(one[0]['name'])}") + ed(x, "p", "one-" + one[0]["id"], " ".join(one[1])) + f"<p>{link(one[0], 'See the full project')}</p>")
    new, moved = listed(x)
    row = lambda p, s: f"<li>{link(p, e(p['name']))}{', ' + homes(pages.units_of(p)) if pages.units_of(p) else ''} in {e(p.get('neighborhoodCouncil') or 'Spokane')}. {ed(x, 'span', 'item-' + p['id'], f"{said(s)} {day_of(s['date'])}.")}</li>"
    if new:
        out.append(ed(x, "h2", "h-new", "New on the map") + f"{img('new', 'Map of the new projects listed below.')}<ol>{''.join(row(*r) for r in new[:9])}</ol>")
    if moved:
        out.append(ed(x, "h2", "h-moved", "Moving ahead") + f"<ul>{''.join(row(*r) for r in moved[:5])}</ul>")
    if fire_text(x):
        out.append(ed(x, "h2", "h-fire", "Rebuilding after the Old Trails Fire") + ed(x, "p", "fire", " ".join(fire_text(x))))
    if ahead(x):
        out.append(ed(x, "h2", "h-next", "Since then, and coming up" if x["site"].get("after") else "Coming up") + f"<ul>{''.join(f'<li><b>{a}:</b> {ed(x, "span", k, b)}</li>' for k, a, b in ahead(x, link))}</ul>")
    if x["site"]["stories"]:
        out.append(ed(x, "h2", "h-reads", "Worth reading") + "<ul>" + "".join(f'<li><a href="{e(s["link"])}">{e(s["headline"])}</a> ({e(s["outlet"])})</li>' for s in x["site"]["stories"]) + "</ul>")
    out.append(f'<p><a href="{url}">See the full month</a> on Spokane in Progress, with more charts and every project linked.</p>')
    letter = "".join(out).replace('href="/', f'href="{origin}/')      # his own links can be short ones
    return f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex"><title>{e(x["title"])}</title><style>body{{max-width:600px;margin:30px auto;padding:0 20px;font:18px/1.55 Georgia,serif}}img{{width:100%}}</style>{autos(x)}</head>\n<body>{letter}</body></html>\n'


def dress(html_, x=None):
    """pages.page()'s document with this feature's stylesheet and script."""
    tag = f' data-month="{x["month"]}" data-auto="{e(x["autoTitle"])}"' if x else ""
    return (html_.replace("</head>", '<link href="/month.css" rel="stylesheet">\n</head>', 1)
            .replace('<body class="page spage">', f'<body class="page spage page--month"{tag}>', 1)
            .replace('<h1 class="spage__hed"', '<h1 class="spage__hed"' + (' data-edit="title"' if x else ""), 1)
            .replace('data-tab="latest"', 'data-tab="latest" aria-current="page"', 1)
            .replace('<script src="/install.js"></script>', '<script src="/install.js"></script>' + (f"\n{autos(x)}" if x else "") + '\n<script src="/month.js"></script>', 1))


def plain(html_):
    return re.sub(r"<[^>]+>", "", html_)


def built(root):
    return (load(root, "projects.json", {}).get("builtAt") or "")[:10]


def run(root=ROOT, today=None, origin=None):
    """The daily build's step. Returns the months written."""
    origin = (origin or pages.ORIGIN).rstrip("/")
    all_ = editions(root, today or built(root))
    if not all_:
        return []
    outline = city_outline(root)
    base = os.path.join(root, DIR)
    for x in all_:
        m = x["month"]
        images = {k: image_name(x, k, h) for k, h in pictures(x, outline).items()}
        images = {k: n for k, n in images.items() if os.path.exists(os.path.join(root, IMAGES, n))}
        card = {"path": f"/{IMAGES}/{images['share']}", "type": "image/jpeg", "width": 1200, "height": 630, "alt": f"{label_of(m)}: {x['title']}"} if images.get("share") else None
        text = plain(words(x, "dek", x["dek"]))
        page = pages.page(origin=origin, path=f"/{DIR}/{m}/", title=f"{label_of(m)}: {NAME.lower()}", og_title=f"{x['title']} · {label_of(m)}",
                          description=text if len(text) <= 165 else text[:162].rsplit(" ", 1)[0] + "…", heading=x["title"],
                          kicker=f"{NAME} · {label_of(m)}", main=body(x, all_, outline), current="/latest", card=card)
        os.makedirs(os.path.join(base, m), exist_ok=True)
        pages.write_if_changed(os.path.join(base, m, "index.html"), dress(page, x))
        pages.write_if_changed(os.path.join(base, m, "newsletter.html"), newsletter(x, images, origin))
    rows = "".join(f'<li><a href="/{DIR}/{x["month"]}/">{e(x["title"])}</a><span>{label_of(x["month"])}{"".join(f" · {n} {w}" for n, w, _ in figures(x)[:3])}</span></li>' for x in reversed(all_))
    index = pages.page(origin=origin, path=f"/{DIR}/", title=f"{NAME}: every month", heading=NAME, kicker="Latest", current="/latest",
                       description="Spokane housing, a month at a time: homes permitted and finished, the line for permits, and new projects on the map.",
                       main=f'<p class="month__dek">Homes permitted and finished, the line for permits, and what’s new on the map, a month at a time.</p><ol class="mpast">{rows}</ol>')
    pages.write_if_changed(os.path.join(base, "index.html"), dress(index))
    want = {x["month"] for x in all_}
    for old in os.listdir(base):
        if os.path.isdir(os.path.join(base, old)) and old not in want:
            shutil.rmtree(os.path.join(base, old))
    new = all_[-1]
    dump(root, NEWEST, {"month": new["month"], "label": label_of(new["month"]), "url": f"/{DIR}/{new['month']}/", "title": new["title"],
                        "figures": [{"n": n, "what": w} for n, w, _ in figures(new)[:3]]})
    print(f"This month in housing: {len(all_)} months, newest {label_of(new['month'])}.")
    return sorted(want)


if __name__ == "__main__":
    if "--read" in sys.argv:
        notes = []
        read_reports(ROOT, notes)
        print("\n".join(notes))
    if "--draw" in sys.argv:
        draw(ROOT, "--all" in sys.argv)
    run(ROOT)
