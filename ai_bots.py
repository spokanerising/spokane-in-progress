"""robots.txt from ai_bots.json (issue #89, phase 4).

Search engines and AI answer bots may read everything but /admin/; AI
training crawlers may read nothing. functions/_middleware.js turns the same
training crawlers away with a 403 when they ignore this file.

    python3 ai_bots.py        # rewrites robots.txt

Standard library only.
"""

import json
import os

ORIGIN = os.environ.get("SITE_ORIGIN", "https://projects.spokanerising.com").rstrip("/")


def load(root="."):
    with open(os.path.join(root, "ai_bots.json"), encoding="utf-8") as handle:
        return json.load(handle)


def robots(bots, origin=ORIGIN):
    blocked = "".join(f"User-agent: {b['token']}\n" for b in bots["blocked"])
    return ("# Spokane in Progress. Search engines and AI answer bots are welcome;\n"
            "# AI training crawlers are not. The data is free to reuse with credit\n"
            f"# (CC BY 4.0): {origin}/projects.csv, and see {origin}/llms.txt.\n"
            "User-agent: *\n"
            "Allow: /\n"
            "Disallow: /admin/\n"
            "Content-Signal: search=yes, ai-input=yes, ai-train=no\n"
            "\n"
            f"{blocked}"
            "Disallow: /\n"
            "\n"
            f"Sitemap: {origin}/sitemap.xml\n")


def write_robots(root=".", origin=ORIGIN):
    text = robots(load(root), origin)
    path = os.path.join(root, "robots.txt")
    try:
        if open(path, encoding="utf-8").read() == text:
            return False
    except OSError:
        pass
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return True


if __name__ == "__main__":
    print("robots.txt", "rewritten" if write_robots() else "unchanged")
