"""Install the local pre-commit checks without replacing a user's custom hook."""
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
path = subprocess.check_output(["git", "rev-parse", "--git-path", "hooks/pre-commit"], cwd=root, text=True)
hook = root / path.strip()
content = """#!/bin/sh
set -eu
python_bin=python
if [ -x .venv/bin/python ]; then python_bin=.venv/bin/python; fi
echo '[pre-commit] ruff + pytest'
"$python_bin" -m ruff check src tests scripts
"$python_bin" -m pytest -q
"""
if hook.exists() and hook.read_text() != content:
    raise SystemExit(f"Existing hook preserved: {hook}")
hook.write_text(content)
hook.chmod(0o755)
print(f"Installed {hook}")
