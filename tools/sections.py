"""The table of contents of a big file, from its section markers (issue 247, A2).
Reads the file each time, so the line numbers are never stale.

  python3 tools/sections.py app.js            sections with line ranges
  python3 tools/sections.py app.js layers     only sections whose title has "layers"
  python3 tools/sections.py                   the biggest files, one line each

Markers: `// ---- title ----`, `/* ---- title ---- */`, `# ---- title ----`, or a
bare `// -----` line, titled by the comment (or function) right after it."""
import os, re, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARK = re.compile(r"^\s*(?://|/\*|#|<!--)\s*-{3,}\s*(.*?)\s*-*\s*(?:\*/|-->)?\s*$")
BIG = ["app.js", "styles.css", "stats.js", "build.py", "chart-builder.js", "editor.js", "admin/index.html", "page.js", "pages.py"]


def title_after(lines, i):
    for line in lines[i + 1:i + 6]:
        s = line.strip()
        if not s or MARK.match(line):
            continue
        s = re.sub(r"^(//|#|/\*|\*)\s?", "", s).rstrip("*/ ").strip()
        m = re.match(r"(?:async\s+)?(?:function|def|class|const|let)\s+([\w$]+)", s)
        return (m.group(1) + "()") if m else s[:70]
    return "(untitled)"


def sections(path):
    lines = open(os.path.join(REPO, path), encoding="utf-8").read().split("\n")
    out = []
    for i, line in enumerate(lines):
        m = MARK.match(line)
        if not m:
            continue
        title = m.group(1).strip(" -") or title_after(lines, i)
        # "# ----\n# Title, maybe several lines\n# ----": the second rule closes the first.
        if out and not m.group(1).strip(" -") and all(
                re.match(r"\s*(//|#|/?\*)", l) for l in lines[out[-1][0]:i]):
            continue
        out.append((i + 1, title))
    return [(start, (out[k + 1][0] - 1) if k + 1 < len(out) else len(lines), t) for k, (start, t) in enumerate(out)], len(lines)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        for f in BIG:
            if os.path.exists(os.path.join(REPO, f)):
                s, n = sections(f)
                print(f"{f:20s} {n:5d} lines, {len(s)} sections")
        sys.exit()
    path, word = sys.argv[1], (sys.argv[2].lower() if len(sys.argv) > 2 else "")
    s, n = sections(path)
    for start, end, t in s:
        if word in t.lower():
            print(f"{start:5d}-{end:<5d} {t}")
