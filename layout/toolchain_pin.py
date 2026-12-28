"""Fail loudly when `klt` lacks a command `layout/toolchain.json` requires."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

PIN_PATH = Path(__file__).resolve().parent / "toolchain.json"


def check(klt: str) -> str:
    """Return the `klt --version` line, or raise SystemExit naming what is missing."""
    pin = json.loads(PIN_PATH.read_text())

    def out(*args: str) -> str:
        return subprocess.run([klt, *args], capture_output=True, text=True, check=True).stdout

    help_text = out("--help")
    listed = set(re.findall(r"^    ([a-z][a-z0-9-]*)\b", help_text, re.M))
    missing = [c for c in pin["klt_required_commands"] if c not in listed]
    if missing:
        raise SystemExit(
            f"{klt} is missing required command(s) {missing}; install the pin with\n"
            f"  uv venv .venv && uv pip install --python .venv/bin/python '{pin['klt_install']}'"
        )
    return out("--version").strip()
