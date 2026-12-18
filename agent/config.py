"""Settings for the trip-planning agent and its test suite.

Every value can be overridden with an environment variable, so a comparison
run needs no code change:

    TRIP_MODEL=gemini-3.5-flash-lite make suite
    TRIP_PROMPT=short make suite
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env_file() -> None:
    """Read .env if it exists, so `make suite` needs no extra tooling."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()

# The agent gets a frozen "today" so relative dates ("next Friday") are
# deterministic in tests. Change it per run with TRIP_TODAY=YYYY-MM-DD.
TODAY = os.environ.get("TRIP_TODAY", "2026-12-10")

# The env var that holds the Gemini API key (see .env.example).
API_KEY_ENV = "GEMINI_API_KEY"

MODEL = os.environ.get("TRIP_MODEL", "gemini-3.8-flash")
SMALL_MODEL = os.environ.get("TRIP_SMALL_MODEL", "gemini-3.5-flash-lite")

# Gemini thinking level: "low", "medium" or "high". Empty = model default.
THINKING = os.environ.get("TRIP_THINKING", "low")

PROMPT_NAME = os.environ.get("TRIP_PROMPT", "default")

DB_PATH = Path(os.environ.get("TRIP_DB", str(ROOT / "results.db")))
FIXTURES_DIR = ROOT / "fixtures"
CASES_DIR = ROOT / "cases"

MAX_TURNS = int(os.environ.get("TRIP_MAX_TURNS", "10"))
MAX_TOKENS = int(os.environ.get("TRIP_MAX_TOKENS", "1024"))

# Pass rule for flaky cases: a case passes a run when this many attempts pass.
PASS_RULE_NUMERATOR = 4
PASS_RULE_DENOMINATOR = 5
