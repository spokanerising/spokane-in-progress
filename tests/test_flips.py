"""tools/flips.py (issue 324, part 2): which of the Atlas's own numbers change the winning building. Moving a number
through a register path, counting lots, what the monthly check reports, and the real search on one lot."""
import json, os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [REPO, os.path.join(REPO, "tools")]
import atlas_health
import flips
import replay
from datetime import date

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

D = {"a": 10, "t": [{"x": 1, "s": [1, 2]}, {"x": 2, "s": [3]}], "on": True, "n": {"k": 3, "_about": "words"}}
before = json.dumps(D)
check(flips.moved(D, "a", 1.2)["a"] == 12 and flips.moved(D, "t[*].x", 2)["t"][1] == {"x": 4, "s": [3]}, "a number, and one field of every type")
check(flips.moved(D, "t[*].s[]", 2)["t"][0]["s"] == [2, 4] and flips.moved(D, "n", 2)["n"] == {"k": 6, "_about": "words"}, "a list; words stay words")
check(flips.scale(True, 2) is True and flips.scale(3, 4 / 3) == 4 and json.dumps(D) == before, "a switch isn't a number, a whole number stays whole, and the original is untouched")

# a is a coin that flips lot 1 when low, lot 2 when high; b never matters.
T, W, R = ("town", "sell", 0.05), ("walk", "rent", 0.03), ("town", "rent", 0.03)
def pick(d, files, lots, today):
    return {"1": [T, W] if d["a"] >= 9 else [("walk", "rent", 0.05), ("town", "sell", 0.03)], "2": [T, R] if d["a"] <= 11 else [("town", "rent", 0.05)], "3": []}
got = flips.flips([{"path": "a"}, {"path": "n.k"}], D, {}, [], "2026-12-21", pick)
check(got == {"a": ["1", "2"], "n.k": []}, f"either way counts, by type or tenure: {got}")
check(flips.flips([{"path": "a", "range": [0.95, 1.05]}], D, {}, [], "2026-12-21", pick) == {"a": []}, "a row's own range")
check(not flips.changed([T, W], [("walk", "rent", 0.05), ("town", "sell", 0.045)]), "half a point ahead is a tie, not a change")
check(flips.changed([T, W], [("walk", "rent", 0.05), ("town", "sell", 0.04)]) and flips.changed([T], []) and flips.changed([], [T]), "a point ahead is; so is fitting nothing, or something at last")
rows = [{"path": "a", "what": "A", "flips": 0}, {"path": "b", "what": "B", "flips": 2}, {"path": "c", "what": "C", "flips": 0}]
new = flips.newly(rows, {"a": ["1"], "b": ["1"], "c": []})
check(len(new) == 1 and new[0].startswith("A (`a`)"), f"only what's new: {new}")

# The real search, on the frozen inputs and one lot: the same winner as the replay's baseline.
lots = [q for q in replay.load(replay.LOTS)["lots"] if q["key"] == "1503 E 10TH AVE"]
files = replay.inputs(False, ())
base = next(q for q in replay.load(replay.BASELINE)["lots"] if q["key"] == "1503 E 10TH AVE")["leading"]
won = flips.winners(replay.load(files["proforma"]), files, lots, replay.TODAY)
check(won["1503 E 10TH AVE"][0] == (base["type"], base["tenure"], base["margin"]), f"{won}")

# Nothing to say, or no token: no comment.
os.environ.pop("GITHUB_TOKEN", None)
check(atlas_health.comment(["x"], date(2026, 12, 21), "T", "t", "f") is None, "quiet off GitHub")
sent = []
class Net:
    def urlopen(self, req, timeout=0):
        sent.append(json.loads(req.data)["body"])
        return self
    def __enter__(self): return self
    def __exit__(self, *a): return False
atlas_health.net = Net()
os.environ.update(GITHUB_TOKEN="t", GITHUB_REPOSITORY="o/r")
atlas_health.comment([], date(2026, 12, 21), "T")
atlas_health.comment(["A line"], date(2026, 12, 21), "Title", "by.py", "Do this.")
atlas_health.comment(["Old"], date(2026, 12, 21))
check(len(sent) == 2 and sent[0] == "**Title, December 21, 2026** (by.py)\n\n- A line\n\nDo this." and "**Atlas data health, December 21, 2026** (atlas_health.py)" in sent[1] and "last good figure" in sent[1], sent)

print(f"test_flips: {ok} checks passed")
