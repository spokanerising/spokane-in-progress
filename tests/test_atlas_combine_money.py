"""Combine lots, the money (issue 331): both ways buy the same lots on the same assumptions. tests/combine-money.js
checks proforma/answer.js and atlas-combine.js: houses bought and cleared once, one sale over several lots, the cost to
join, lots nothing fits on, and fees by size."""
import subprocess
from pathlib import Path

subprocess.run(["node", "tests/combine-money.js"], cwd=Path(__file__).resolve().parents[1], check=True)
