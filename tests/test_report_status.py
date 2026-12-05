"""report_status.py (issues #38 and #57): which permit reports are in, which are
due and missing, and the reminder issues it opens and closes (GitHub faked)."""
import datetime as dt, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import report_status as rs

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

D = dt.date
weekly = ["daily-activity-report-2026-11-23.pdf", "daily-activity-report-2026-04-05.pdf",
          "daily-activity-report-2026-04-13.pdf", "README.md"]
processed = {"daily-activity-report-2026-04-13.pdf:abc:v3": {"to": "4/13/2026"}}

check(rs.sunday_on_or_before(D(2026, 11, 23)) == D(2026, 11, 22), "Monday file -> Sunday before")
check(rs.sunday_on_or_before(D(2026, 11, 22)) == D(2026, 11, 22), "Sunday stays")
check(rs.nice(D(2026, 9, 6)) == "Sept. 6" and rs.nice(D(2026, 3, 1)) == "March 1", "AP month style")

st = rs.status(D(2026, 11, 28), weekly, ["monthly-permit-report-2026-10.pdf"], processed)
w, m = st["weekly"], st["monthly"]
check(w["latest"]["week"] == "2026-11-22" and not w["overdue"], w)
check(w["count"] == 3, "README isn't a report")
missing = [x["week"] for x in w["missing"]]
check("2026-04-05" not in missing and "2026-04-12" not in missing, "the 4/13 report (to 4/13) fills the week of 4/12")
check(missing[0] == "2026-01-04" and missing[-1] == "2026-11-15", missing[-3:])
check([l["date"] for l in w["missing"][-1]["links"]] == ["2026-11-15", "2026-11-16"], "Sunday and Monday links")
check(w["missing"][0]["links"][0]["url"].endswith("/2026/daily-activity-report-2026-01-04.pdf"), "city URL")
check(m["latest"] == "2026-10" and m["expected"] == "2026-10" and not m["overdue"], m)
check(m["missing"][0]["url"].endswith("/presentations/2026/02/monthly-permit-report.pdf"), "January report is in the February folder")
check(not rs.reminders(st), "nothing due on Nov. 28")
# Direct links to the city's PDFs for the latest and the next report (issue 197).
check(w["latest"]["url"].endswith("/daily-activity-report/2026/daily-activity-report-2026-11-23.pdf"), "the latest weekly file's own link")
check(w["next"]["week"] == "2026-11-29" and [l["date"] for l in w["next"]["links"]] == ["2026-11-29", "2026-11-30"], w["next"])
check(m["latestUrl"].endswith("/presentations/2026/11/monthly-permit-report.pdf")
      and m["next"] == {"month": "2026-11", "url": m["next"]["url"]} and m["next"]["url"].endswith("/2026/12/monthly-permit-report.pdf"), m["next"])
late = rs.status(D(2026, 12, 2), weekly, [], processed)["weekly"]
check(late["overdue"] and late["next"]["week"] == "2026-11-29", "when a week is due, it's the next one to get")
g = rs.status(D(2026, 12, 5), weekly, [], processed, ["official-gazette-2026-12-02.pdf"])["gazette"]
check(g["latestUrl"].endswith("/officialgazettes/2026/12/official-gazette-2026-12-02.pdf") and g["next"]["date"] == "2026-12-09"
      and g["next"]["url"].endswith("/2026/12/official-gazette-2026-12-09.pdf"), g)
check(rs.status(D(2026, 12, 5), weekly, [], processed, [])["gazette"]["latestUrl"] is None, "no Gazette yet, no link")

# Monday: the week ending Sunday isn't due yet; Tuesday it is.
check(not rs.status(D(2026, 11, 30), weekly, [], processed)["weekly"]["overdue"], "not due Monday")
tue = rs.status(D(2026, 12, 1), weekly, ["monthly-permit-report-2026-10.pdf"], processed)
due = rs.reminders(tue)
check(list(due) == ["Weekly permit report due: week ending Nov. 29"], due)
check("daily-activity-report-2026-11-30.pdf" in next(iter(due.values())), "issue links Monday's file")
# Monthly: due on the 20th of the following month.
check(not rs.status(D(2026, 12, 19), weekly, ["monthly-permit-report-2026-10.pdf"])["monthly"]["overdue"], "Nov. report not due Dec. 19")
check(rs.status(D(2026, 12, 20), weekly, ["monthly-permit-report-2026-10.pdf"])["monthly"]["expected"] == "2026-11", "due Dec. 20")
check(rs.status(D(2027, 1, 25), [], [])["monthly"]["expected"] == "2026-12", "across the year end")

# The Official Gazette: out Wednesdays, due Thursday, missing since Oct. 2026.
g = rs.status(D(2026, 11, 28), [], [], None, ["official-gazette-2026-11-18.pdf", "urbdev-agenda-2026-11-16.pdf"])["gazette"]
check(g["latest"] == "2026-11-18" and g["expected"] == "2026-11-25" and g["overdue"], g)
check([m["date"] for m in g["missing"]][0] == "2026-10-07" and len(g["missing"]) == 7, g["missing"])
check(g["missing"][-1]["url"].endswith("/officialgazettes/2026/11/official-gazette-2026-11-25.pdf"), g["missing"][-1])
check(rs.status(D(2026, 11, 25), [], [])["gazette"]["expected"] == "2026-11-18", "not due on the Wednesday itself")
check(rs.status(D(2026, 11, 26), [], [])["gazette"]["expected"] == "2026-11-25", "due the Thursday")

# Reminder issues, against a fake GitHub.
issues, calls = [], []
def fake_gh(*args, data=None):
    calls.append((args, data))
    method = args[1] if args[0] == "-X" else "GET"
    path = args[-1]
    if method == "GET":
        return [i for i in issues]
    if path.endswith("/labels"):
        raise RuntimeError("already exists")
    if path.endswith("/issues"):
        issues.append({"number": 100 + len(issues), "title": data["title"], "state": "open"})
        return issues[-1]
    if method == "PATCH":
        n = int(path.rsplit("/", 1)[1])
        next(i for i in issues if i["number"] == n)["state"] = data["state"]
    return {}
rs.gh = fake_gh
R = "spokanerising/spokane-in-progress"
rs.sync_issues(due, R, "spokanerising")
check(len(issues) == 1 and issues[0]["state"] == "open", issues)
opened = [d for a, d in calls if d and "assignees" in d]
check(opened[0]["assignees"] == ["spokanerising"] and opened[0]["labels"] == ["reminder"], "assigned to Anthony, labeled")
rs.sync_issues(due, R, "spokanerising")
check(len(issues) == 1, "not opened twice")
# Cleared on /admin/ as checked and not out (issue 145): off the lists, not due.
clr = rs.status(D(2026, 12, 1), weekly, ["monthly-permit-report-2026-10.pdf"], processed,
                ["official-gazette-2026-11-18.pdf"], {"weekly-2026-11-29", "weekly-2026-11-15", "monthly-2026-03", "gazette-2026-11-25"})
check(not clr["weekly"]["overdue"] and "2026-11-15" not in [x["week"] for x in clr["weekly"]["missing"]], "cleared weeks")
check("2026-03" not in [x["month"] for x in clr["monthly"]["missing"]], "cleared month")
check(not clr["gazette"]["overdue"] and "2026-11-25" not in [x["date"] for x in clr["gazette"]["missing"]], "cleared gazette")
check(rs.reminders(clr) == {}, "no reminder for a cleared week")

# A week later still nothing uploaded: the old issue closes, a new one opens.
due2 = rs.reminders(rs.status(D(2026, 12, 8), weekly, ["monthly-permit-report-2026-10.pdf"], processed))
rs.sync_issues(due2, R, "spokanerising")
check([i["state"] for i in issues] == ["closed", "open"] and "Dec. 6" in issues[1]["title"], issues)
check(any(d and "newer report" in d.get("body", "") for a, d in calls), "closing comment points to the newer one")
# Uploaded: closes.
rs.sync_issues({}, R, "spokanerising")
check(all(i["state"] == "closed" for i in issues), "closed once uploaded")
# A month closed by hand stays closed.
issues.append({"number": 200, "title": "Monthly permit report due: November 2026", "state": "closed"})
n = len(issues)
rs.sync_issues({"Monthly permit report due: November 2026": "x"}, R, "spokanerising")
check(len(issues) == n, "a closed-by-hand month isn't reopened")

print(f"{ok} checks passed")
