"""Loads settings from .env (kept out of git) before any other module reads them."""
import os
from pathlib import Path

env = Path(__file__).parent.parent / ".env"
if env.exists():
    for line in env.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"'))
