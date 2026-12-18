"""Public data plan, session 6: the card, the worker and the downloads give the same answer (tests/session6.js)."""
import subprocess
from pathlib import Path

subprocess.run(["node", "tests/session6.js"], cwd=Path(__file__).resolve().parents[1], check=True)
