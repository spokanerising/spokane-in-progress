"""Which of the city's permit reports are in permit-reports/, and which are
missing or due (issues #38 and #57). Also the weekly Official Gazette in
permit-reports/agendas/, for MFTE contracts (issue #72).

    python3 report_status.py           writes data/report-status.json (for /admin/)
    python3 report_status.py --remind  also opens or closes "report due" issues
                                       on GitHub (run by report-reminder.yml)

Weekly reports: each covers a week ending on a Sunday. The city dates the file
that Sunday or the Monday after, so a week is keyed by the Sunday on or before
the report's last day. A week counts as due two days after it ends.

Monthly reports: the report for month M is presented to the council in month
M+1, usually by mid-month, so it counts as due on the 20th of M+1. The city
skips some months; closing that month's reminder issue by hand stops it coming
back, and so does "Checked, not out" on /admin/ (issue 145).
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys

INBOX = "permit-reports"
MONTHLY_INBOX = os.path.join(INBOX, "monthly")
GAZETTE_INBOX = os.path.join(INBOX, "agendas")
PROCESSED = os.path.join("data", "permit-reports", "processed.json")
OUT = os.path.join("data", "report-status.json")
BACKFILL_FROM = dt.date(2026, 1, 1)     # missing lists start here
MONTHLY_DUE_DAY = 20

INDEX_URL = "https://my.spokanecity.org/business/resources/"
WEEKLY_URL = ("https://static.spokanecity.org/documents/business/statistics/daily-activity-report/"
              "{y}/daily-activity-report-{d}.pdf")
MONTHLY_URL = ("https://static.spokanecity.org/documents/bcc/committees/urban-development/presentations/"
               "{y}/{m:02d}/monthly-permit-report.pdf")
GAZETTE_URL = ("https://static.spokanecity.org/documents/officialgazettes/{y}/{m:02d}/"
               "official-gazette-{d}.pdf")
GAZETTE_INDEX = "https://my.spokanecity.org/gazettes/"
GAZETTE_FROM = dt.date(2026, 10, 1)     # contracts before this were typed into data/incentives.csv
GAZETTE_NAME = re.compile(r"official-gazette-(\d{4}-\d{2}-\d{2})", re.I)
WEEKLY_NAME = re.compile(r"daily-activity-report-(\d{4}-\d{2}-\d{2})", re.I)
MONTHLY_NAME = re.compile(r"monthly-permit-report-(\d{4})-(\d{2})", re.I)
LABEL = "reminder"


def sunday_on_or_before(day):
    return day - dt.timedelta(days=(day.weekday() + 1) % 7)


def month_add(year, month, n):
    i = year * 12 + month - 1 + n
    return i // 12, i % 12 + 1


AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]


def nice(day):
    return f"{AP_MONTHS[day.month - 1]} {day.day}"


def month_name(ym):
    year, month = map(int, ym.split("-"))
    return f"{dt.date(year, month, 1):%B} {year}"


def report_ends(processed):
    """File name -> the report's last day, from what permit_reports.py read."""
    ends = {}
    for key, info in (processed or {}).items():
        name = key.split(":")[0]
        try:
            ends[name] = dt.datetime.strptime(info.get("to", ""), "%m/%d/%Y").date()
        except ValueError:
            pass
    return ends


def weekly_links(sunday):
    return [{"date": d.isoformat(), "label": f"{d:%a}., {nice(d)}",
             "url": WEEKLY_URL.format(y=d.year, d=d.isoformat())}
            for d in (sunday, sunday + dt.timedelta(days=1))]


def wednesday_on_or_before(day):
    return day - dt.timedelta(days=(day.weekday() - 2) % 7)


def gazette_status(today, files, checked=frozenset()):
    """The weekly Official Gazette (out on Wednesdays, counted due the day
    after): the latest uploaded, the one due, and the ones missing since
    GAZETTE_FROM. Not a reminder issue, just the editor page."""
    dates = set()
    for name in files:
        m = GAZETTE_NAME.search(name)
        if m:
            dates.add(dt.date.fromisoformat(m.group(1)))
    expected = wednesday_on_or_before(today - dt.timedelta(days=1))
    missing, day = [], wednesday_on_or_before(GAZETTE_FROM + dt.timedelta(days=6))
    while day <= expected:
        if day not in dates and f"gazette-{day.isoformat()}" not in checked:
            missing.append({"date": day.isoformat(), "label": f"{nice(day)}, {day.year}",
                            "url": GAZETTE_URL.format(y=day.year, m=day.month, d=day.isoformat())})
        day += dt.timedelta(days=7)
    latest = max(dates) if dates else None
    url = lambda d: GAZETTE_URL.format(y=d.year, m=d.month, d=d.isoformat())
    nxt = expected if not latest or latest < expected else expected + dt.timedelta(days=7)
    return {"indexUrl": GAZETTE_INDEX, "latest": latest.isoformat() if latest else None, "count": len(dates),
            "latestUrl": url(latest) if latest else None, "next": {"date": nxt.isoformat(), "url": url(nxt)},
            "expected": expected.isoformat(),
            "overdue": (not latest or latest < expected) and f"gazette-{expected.isoformat()}" not in checked,
            "missing": missing}


def status(today, weekly_files, monthly_files, processed=None, gazette_files=(), checked=frozenset()):
    """checked: reports cleared on /admin/ as checked and not out (issue 145),
    as "weekly-<Sunday>", "monthly-<YYYY-MM>" or "gazette-<Wednesday>". They
    leave the missing lists and don't count as due."""
    ends = report_ends(processed)
    weeks = {}
    for name in weekly_files:
        m = WEEKLY_NAME.search(name)
        if not m:
            continue
        end = ends.get(name) or dt.date.fromisoformat(m.group(1))
        weeks[sunday_on_or_before(end)] = name
    expected_week = sunday_on_or_before(today - dt.timedelta(days=2))
    latest_week = max(weeks) if weeks else None
    missing_weeks = []
    sunday = sunday_on_or_before(BACKFILL_FROM + dt.timedelta(days=6))
    while sunday <= expected_week:
        if sunday not in weeks and f"weekly-{sunday.isoformat()}" not in checked:
            missing_weeks.append({"week": sunday.isoformat(), "label": f"Week ending {nice(sunday)}",
                                  "links": weekly_links(sunday)})
        sunday += dt.timedelta(days=7)

    months = set()
    for name in monthly_files:
        m = MONTHLY_NAME.search(name)
        if m:
            months.add(f"{m.group(1)}-{m.group(2)}")
    back = 1 if today.day >= MONTHLY_DUE_DAY else 2
    ey, em = month_add(today.year, today.month, -back)
    expected_month = f"{ey}-{em:02d}"
    missing_months = []
    y, m = BACKFILL_FROM.year, BACKFILL_FROM.month
    while f"{y}-{m:02d}" <= expected_month:
        ym = f"{y}-{m:02d}"
        if ym not in months and f"monthly-{ym}" not in checked:
            cy, cm = month_add(y, m, 1)
            missing_months.append({"month": ym, "label": month_name(ym),
                                   "url": MONTHLY_URL.format(y=cy, m=cm)})
        y, m = month_add(y, m, 1)

    latest = None
    if latest_week:
        name = weeks[latest_week]
        dated = WEEKLY_NAME.search(name).group(1)      # the city's file: its own date, not the week's
        latest = {"week": latest_week.isoformat(), "file": name,
                  "to": (ends.get(name) or latest_week).isoformat(),
                  "url": WEEKLY_URL.format(y=dated[:4], d=dated)}
    next_week = expected_week if not latest_week or latest_week < expected_week else expected_week + dt.timedelta(days=7)
    latest_month = max(months) if months else None
    def monthly_url(ym):     # posted under the month after the one it covers
        y, m = month_add(int(ym[:4]), int(ym[5:]), 1)
        return MONTHLY_URL.format(y=y, m=m)
    if latest_month and latest_month >= expected_month:
        ny, nm = month_add(int(latest_month[:4]), int(latest_month[5:]), 1)
        next_month = f"{ny}-{nm:02d}"
    else:
        next_month = expected_month
    return {
        "indexUrl": INDEX_URL,
        "weekly": {"latest": latest, "count": len(weeks), "expected": expected_week.isoformat(),
                   "next": {"week": next_week.isoformat(), "links": weekly_links(next_week)},
                   "overdue": (not latest_week or latest_week < expected_week)
                              and f"weekly-{expected_week.isoformat()}" not in checked,
                   "missing": missing_weeks},
        "monthly": {"latest": latest_month, "count": len(months),
                    "latestUrl": monthly_url(latest_month) if latest_month else None,
                    "next": {"month": next_month, "url": monthly_url(next_month)},
                    "expected": expected_month,
                    "overdue": (not months or max(months) < expected_month)
                               and f"monthly-{expected_month}" not in checked,
                    "missing": missing_months},
        "gazette": gazette_status(today, gazette_files, checked),
    }


def reminders(st):
    """The reminder issues that should be open now: {title: body}."""
    due = {}
    admin = "https://projects.spokanerising.com/admin/"
    if st["weekly"]["overdue"]:
        week = dt.date.fromisoformat(st["weekly"]["expected"])
        links = " or ".join(f"[{l['label']}]({l['url']})" for l in weekly_links(week))
        due[f"Weekly permit report due: week ending {nice(week)}"] = (
            f"The city's weekly permit report for the week ending {nice(week)} should be out, and it isn't "
            f"in `permit-reports/` yet.\n\n"
            f"1. Download it: {links} (the city dates the file one or the other), or find it on the "
            f"[city's reports page]({st['indexUrl']}) under Building Permit Statistics → Weekly Activity Reports.\n"
            f"2. Upload it on the [editor page]({admin}) under **Permit reports**.\n\n"
            f"This issue closes itself once the report is uploaded.")
    if st["monthly"]["overdue"]:
        ym = st["monthly"]["expected"]
        y, m = map(int, ym.split("-"))
        cy, cm = month_add(y, m, 1)
        due[f"Monthly permit report due: {month_name(ym)}"] = (
            f"The city's monthly DSC permit report for {month_name(ym)} is usually presented to the council "
            f"by mid-{dt.date(cy, cm, 1):%B}, and it isn't in `permit-reports/monthly/` yet.\n\n"
            f"1. Download it: [{month_name(ym)} report]({MONTHLY_URL.format(y=cy, m=cm)}). If that link "
            f"doesn't work, the city may have skipped this month: just close this issue and it won't come back.\n"
            f"2. Upload it on the [editor page]({admin}) under **Permit reports**, as the {month_name(ym)} report.\n\n"
            f"This issue closes itself once the report is uploaded.")
    return due


def gh(*args, data=None):
    out = subprocess.run(["gh", "api", *args] + (["--input", "-"] if data is not None else []),
                         input=json.dumps(data) if data is not None else None,
                         capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(out.stderr.strip() or out.stdout.strip())
    return json.loads(out.stdout) if out.stdout.strip() else None


def sync_issues(due, repo, assignee):
    try:
        gh("-X", "POST", f"repos/{repo}/labels", data={"name": LABEL, "color": "b60205",
           "description": "A permit report is due (opened and closed automatically)"})
    except RuntimeError:
        pass  # already there
    issues = gh(f"repos/{repo}/issues?labels={LABEL}&state=all&per_page=100")
    seen = {i["title"] for i in issues}
    for i in issues:
        if i["state"] == "open" and i["title"] not in due:
            kind = i["title"].split(":")[0]
            newer = next((t for t in due if t.startswith(kind)), None)
            note = (f"A newer report is due now: \"{newer}\". Closing this one." if newer
                    else "The report is in `permit-reports/`. Closing.")
            gh("-X", "POST", f"repos/{repo}/issues/{i['number']}/comments", data={"body": note})
            gh("-X", "PATCH", f"repos/{repo}/issues/{i['number']}", data={"state": "closed"})
            print(f"closed #{i['number']} {i['title']}")
    for title, body in due.items():
        if title in seen:
            continue  # open already, or closed by hand (a skipped month): leave it
        made = gh("-X", "POST", f"repos/{repo}/issues",
                  data={"title": title, "body": body, "labels": [LABEL],
                        "assignees": [assignee] if assignee else []})
        print(f"opened #{made['number']} {title}")


def main(argv):
    today = dt.date.fromisoformat(os.environ["TODAY"]) if os.environ.get("TODAY") else dt.date.today()
    list_pdfs = lambda d: sorted(f for f in os.listdir(d) if f.lower().endswith(".pdf")) if os.path.isdir(d) else []
    try:
        processed = json.load(open(PROCESSED, encoding="utf-8"))
    except (OSError, ValueError):
        processed = {}
    try:
        from edits import checked_reports
        checked = checked_reports()
    except Exception as error:   # never let this stop the status page
        print(f"Couldn't read the cleared reports: {error}")
        checked = set()
    st = status(today, list_pdfs(INBOX), list_pdfs(MONTHLY_INBOX), processed, list_pdfs(GAZETTE_INBOX), checked)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(st, handle, indent=1)
        handle.write("\n")
    w, m = st["weekly"], st["monthly"]
    print(f"weekly: latest {w['latest'] and w['latest']['week']}, due {w['expected']}, "
          f"{'OVERDUE' if w['overdue'] else 'ok'}, {len(w['missing'])} missing since {BACKFILL_FROM}")
    print(f"monthly: latest {m['latest']}, due {m['expected']}, {'OVERDUE' if m['overdue'] else 'ok'}, "
          f"{len(m['missing'])} missing")
    g = st["gazette"]
    print(f"gazette: latest {g['latest']}, due {g['expected']}, {len(g['missing'])} missing since {GAZETTE_FROM}")
    if "--remind" in argv:
        repo = os.environ.get("GITHUB_REPOSITORY", "spokanerising/spokane-in-progress")
        sync_issues(reminders(st), repo, os.environ.get("REMIND_ASSIGNEE", repo.split("/")[0]))


if __name__ == "__main__":
    main(sys.argv[1:])
