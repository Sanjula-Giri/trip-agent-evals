"""Promptfoo provider that runs the real agent and returns its graded trace."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.cases import load_cases  # noqa: E402
from agent.config import API_KEY_ENV  # noqa: E402
from agent.grading import grade_case  # noqa: E402
from agent.loop import run_agent  # noqa: E402

CASES = {case["id"]: case for case in load_cases()}


def call_api(prompt, options, context):  # noqa: ARG001
    case_id = (context.get("vars") or {}).get("case_id")
    case = CASES.get(case_id)
    if case is None:
        return {"error": f"unknown case_id {case_id!r}"}
    if not os.environ.get(API_KEY_ENV):
        return {"error": f"{API_KEY_ENV} is not set"}

    trace = run_agent(case["request"])
    result = grade_case(case, trace)
    payload = result.to_dict()
    payload["answer_excerpt"] = trace.answer[:400]
    payload["trace_summary"] = [
        {"name": call.name, "args": call.args} for call in trace.tool_calls
    ]
    payload["notes"] = result.detail.get("notes", [])

    return {
        "output": json.dumps(payload),
        "metadata": {
            "case_id": case_id,
            "model": trace.model,
            "prompt_name": trace.prompt_name,
            "prompt_hash": trace.prompt_hash,
            "tokens": trace.usage,
        },
    }
