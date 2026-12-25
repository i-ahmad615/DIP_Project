"""The load test itself, with two people for a moment, so that it still works when it is needed."""

import subprocess
import sys
from pathlib import Path


def test_the_load_test_works():
    script = Path(__file__).with_name("load.py")
    command = [sys.executable, str(script), "--people", "1", "2", "--seconds", "1.5"]
    ended = subprocess.run(command, capture_output=True, text=True, timeout=100)
    assert ended.returncode == 0, ended.stderr
    assert "for 2 people at the same time, or more" in ended.stdout, ended.stdout
