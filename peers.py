"""How Spokane compares (issue #8): homes authorized per household and per
resident in Spokane and its peer cities.

PROBE STAGE: this first version only looks at what the Census files hold for
the nine cities and saves it to data/peers-probe.txt, so the real parser can
be written against the actual files. Run on GitHub (the workspace can't reach
census.gov): python3 peers.py --probe
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request

import net

KEY = os.environ.get("CENSUS_API_KEY", "").strip()
BPS_DIR = "https://www2.census.gov/econ/bps/Place/West%20Region/"
POPEST = ["https://www2.census.gov/programs-surveys/popest/datasets/2020-2024/cities/totals/",
          "https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/cities/totals/",
          "https://www2.census.gov/programs-surveys/popest/datasets/2010-2020/cities/"]

# name, state FIPS, place FIPS, BPS name prefix
CITIES = [
    ("Spokane", "53", "67000", "spokane"),
    ("Tacoma", "53", "70000", "tacoma"),
    ("Vancouver", "53", "74060", "vancouver"),
    ("Seattle", "53", "63000", "seattle"),
    ("Boise", "16", "08830", "boise"),
    ("Reno", "32", "60600", "reno"),
    ("Salt Lake City", "49", "67000", "salt lake"),
    ("Eugene", "41", "23850", "eugene"),
    ("Missoula", "30", "50200", "missoula"),
]

out = []


def say(*parts):
    line = " ".join(str(p) for p in parts)
    print(line)
    out.append(line)


def get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "spokane-in-progress (projects.spokanerising.com)"})
    with net.urlopen(req, timeout=timeout) as r:
        return r.read().decode("latin-1")


def listing(url):
    try:
        html = get(url)
    except Exception as e:  # noqa: BLE001
        say("LIST FAILED", url, e)
        return []
    return sorted(set(h for h in re.findall(r'href="([^"?/][^"]*)"', html) if not h.startswith("http")))


def probe_bps():
    names = listing(BPS_DIR)
    say(f"== BPS {BPS_DIR}: {len(names)} files")
    say("  ", " ".join(names))
    annual = [n for n in names if re.match(r"we\d{4}y\.txt$", n, re.I)]
    say("== annual-looking files:", annual)
    for i, name in enumerate(annual):
        try:
            text = get(BPS_DIR + name, timeout=120)
        except Exception as e:  # noqa: BLE001
            say("FAILED", name, e)
            continue
        lines = text.splitlines()
        say(f"== {name}: {len(lines)} lines")
        if i in (0, len(annual) // 2, len(annual) - 1):
            for l in lines[:3]:
                say("  HEAD", l)
        for l in lines:
            low = l.lower()
            for _, st, _, prefix in CITIES:
                cells = [c.strip().lower() for c in l.split(",")]
                if len(cells) > 2 and cells[1].lstrip("0") == st.lstrip("0") and any(c.startswith(prefix) for c in cells):
                    say("  ROW", l)
                    break


def probe_acs():
    say("== ACS 1-year households (B11001_001E) and population (B01003_001E)")
    for year in range(2005, 2027):
        if year == 2020:
            continue
        for name, st, place, _ in CITIES:
            params = {"get": "NAME,B11001_001E,B01003_001E", "for": f"place:{place}", "in": f"state:{st}"}
            if KEY:
                params["key"] = KEY
            url = f"https://api.census.gov/data/{year}/acs/acs1?" + urllib.parse.urlencode(params)
            try:
                rows = json.loads(get(url))
                say(" ", year, rows[1])
            except Exception as e:  # noqa: BLE001
                say(" ", year, name, "FAILED", str(e)[:120])
                if name == "Spokane":
                    break   # year not out yet


def probe_pep():
    for d in POPEST:
        names = listing(d)
        say(f"== POPEST {d}: {names}")
        for n in names:
            if re.match(r"sub-est20\d\d(_all)?\.csv$", n, re.I):
                try:
                    lines = get(d + n, timeout=180).splitlines()
                except Exception as e:  # noqa: BLE001
                    say("FAILED", n, e)
                    continue
                say(f"== {n}: {len(lines)} lines")
                say("  HEAD", lines[0])
                for l in lines:
                    c = l.split(",")
                    if len(c) > 4 and c[0] == "162" and any(c[1] == st and c[3] == pl for _, st, pl, _ in CITIES):
                        say("  ROW", l)


if __name__ == "__main__":
    if "--probe" not in sys.argv:
        sys.exit("only --probe for now")
    for step in (probe_bps, probe_acs, probe_pep):
        try:
            step()
        except Exception as e:  # noqa: BLE001
            say("STEP FAILED", step.__name__, e)
    os.makedirs("data", exist_ok=True)
    with open("data/peers-probe.txt", "w") as f:
        f.write("\n".join(out) + "\n")
