"""One plain-language GitHub issue when the data refresh or the tests fail on
main, instead of a pile of red X emails (issue #79).

    python3 tools/refresh_alert.py fail refresh   after a failed refresh
    python3 tools/refresh_alert.py ok refresh     after a good one: closes the issue
    (the same with "tests" for the test run after a refresh)

The issue is assigned to Anthony, so GitHub emails him once. A second failure
adds a comment instead of a new issue. It closes itself after the next good
run. Reads refresh.log (written by tools/refresh.sh) for the reason.
Needs GH_TOKEN with issues: write. Standard library only.
"""
import json, os, re, subprocess, sys
from datetime import datetime
from zoneinfo import ZoneInfo

KINDS = {
    "refresh": ("refresh-alert", "Data refresh needs a look",
                "The daily data refresh (opened and closed automatically)"),
    "tests": ("tests-alert", "Site tests failing after a data refresh",
              "The site's tests failed on main (opened and closed automatically)"),
}


def gh(*args, data=None):
    out = subprocess.run(["gh", "api", *args] + (["--input", "-"] if data is not None else []),
                         input=json.dumps(data) if data is not None else None, capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(out.stderr.strip() or out.stdout.strip())
    return json.loads(out.stdout) if out.stdout.strip() else None


def reason(log):
    """What went wrong, in a sentence, and what to do about it."""
    held = re.search(r"NOT PUBLISHED\. (.+)", log)
    if held:
        todo = ("If you hid or removed a lot of projects on purpose: on GitHub, go to **Actions → Refresh project "
                "data → Run workflow**, tick **Publish even if projects dropped**, and run it. Otherwise it's "
                "usually a city service having a bad day, and the next refresh will publish normally.")
        return held.group(1).strip(), todo
    errors = re.findall(r"^(\w+(?:Error|Exception)\b.*)$", log, re.M)
    if errors:
        return (f"The build crashed: `{errors[-1][:300]}`. That's a bug in the code, not the data.",
                "Ask Claude in the Spokane in Progress project to fix it, and paste this issue's link.")
    return ("A step of the refresh failed (installing tools, or saving to GitHub). The log has the details.",
            "Usually nothing: the next refresh tries again. If this issue is still open tomorrow, "
            "ask Claude in the Spokane in Progress project to look, and paste this issue's link.")


def main(mode, kind):
    label, title, label_note = KINDS[kind]
    repo = os.environ.get("GITHUB_REPOSITORY", "spokanerising/spokane-in-progress")
    run = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
    when = datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%b. %-d at %-I:%M %p").replace("AM", "a.m.").replace("PM", "p.m.")
    open_issues = gh(f"repos/{repo}/issues?labels={label}&state=open&per_page=10") or []

    if mode == "ok":
        for issue in open_issues:
            gh("-X", "POST", f"repos/{repo}/issues/{issue['number']}/comments",
               data={"body": f"Fixed itself: [the run on {when}]({run}) worked. Closing."})
            gh("-X", "PATCH", f"repos/{repo}/issues/{issue['number']}", data={"state": "closed", "state_reason": "completed"})
        return

    try:
        log = open("refresh.log", encoding="utf-8", errors="replace").read()
    except OSError:
        log = ""
    if kind == "tests":
        what, todo = ("The site's tests failed after the data refresh, so something in today's data may look "
                      "wrong on the site.", "Ask Claude in the Spokane in Progress project to look, and paste "
                      "this issue's link. The screenshots are attached to the run.")
    else:
        what, todo = reason(log)
    if open_issues:
        number = open_issues[0]["number"]
        gh("-X", "POST", f"repos/{repo}/issues/{number}/comments",
           data={"body": f"Failed again on {when} ([the run]({run})): {what}"})
        print(f"Added to #{number}.")
        return

    try:
        gh("-X", "POST", f"repos/{repo}/labels", data={"name": label, "color": "b60205", "description": label_note})
    except RuntimeError:
        pass  # already there
    readers = ("**What readers see:** the last good data. Nothing is broken on the site; it just isn't "
               "updating until a refresh works.") if kind == "refresh" else (
               "**What readers see:** the new data is live. The tests check it after it's published.")
    body = (f"**What happened ({when}):** {what}\n\n{readers}\n\n**What to do:** {todo}\n\n"
            f"[The run on GitHub]({run}). This issue closes itself after the next good run.")
    assignee = os.environ.get("ALERT_ASSIGNEE", repo.split("/")[0])
    out = gh("-X", "POST", f"repos/{repo}/issues",
             data={"title": title, "body": body, "labels": [label], "assignees": [assignee]})
    print(f"Opened #{out['number']}.")


if __name__ == "__main__":
    mode, kind = (sys.argv[1:] + ["", "refresh"])[:2]
    if mode not in ("fail", "ok") or kind not in KINDS:
        sys.exit(__doc__)
    main(mode, kind)
