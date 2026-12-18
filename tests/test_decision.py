"""Run the offline policy and worked example on Session 1's frozen inputs."""
import subprocess
from pathlib import Path

subprocess.run(["node", "tests/session4.js"], cwd=Path(__file__).resolve().parents[1], check=True)
