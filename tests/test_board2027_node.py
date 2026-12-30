"""Exercise the browser paper planner during the regular pytest run."""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_board2027_planner():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for the browser planner checks")
    root = Path(__file__).resolve().parents[1]
    subprocess.run([node, "tests/board2027.cjs"], cwd=root, check=True, timeout=30)
