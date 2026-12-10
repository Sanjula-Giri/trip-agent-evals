"""One parametrized test over every case in cases/.

Each case runs the real agent, grades the trace in three parts, and writes the
result to SQLite. Without ANTHROPIC_API_KEY the whole file is skipped, so
`pytest` still works offline.
"""

from __future__ import annotations

import json
import os

import pytest

from agent import db
from agent.cases import load_cases
from agent.config import MODEL, PROMPT_NAME
from agent.grading import grade_case
from agent.loop import run_agent
from agent.prompts import prompt_hash

CASES = load_cases()
pytestmark = pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"),
    reason="ANTHROPIC_API_KEY is not set",
)


@pytest.fixture(scope="session")
def run_id():
    existing = os.environ.get("TRIP_RUN_ID")
    if existing:
        return existing
    created = db.new_run_id()
    db.create_run(
        created,
        model=MODEL,
        prompt_name=PROMPT_NAME,
        prompt_hash=prompt_hash(PROMPT_NAME),
    )
    yield created
    db.finish_run(created)


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_case(case: dict, run_id: str) -> None:
    attempt = int(os.environ.get("TRIP_ATTEMPT", "1"))
    trace = run_agent(case["request"])
    result = grade_case(case, trace)
    db.save_result(
        result,
        run_id=run_id,
        attempt=attempt,
        model=trace.model,
        prompt_hash=trace.prompt_hash,
    )
    if not result.passed:
        print(trace.pretty())
        print(json.dumps(result.detail["notes"], indent=2))
    assert result.passed, "; ".join(result.detail["notes"])
