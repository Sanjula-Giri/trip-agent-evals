"""A small Claude grader for checks that code cannot make.

Used only when a case has an `answer_rubric`. Keep rubrics short and binary.
"""

from __future__ import annotations

import json
import os

RUBRIC_TEMPLATE = """You grade one travel-agent answer against a rubric.

Traveller request:
{request}

Agent answer:
{answer}

Rubric:
{rubric}

Reply with JSON only, on one line: {{"pass": true, "reason": "..."}}
Use pass=false when the answer breaks the rubric in any clear way."""


def judge_answer(answer: str, case: dict, *, model: str) -> tuple[bool, str]:
    from anthropic import Anthropic

    if not os.environ.get("ANTHROPIC_API_KEY"):
        return True, "judge skipped: no ANTHROPIC_API_KEY"
    client = Anthropic()
    prompt = RUBRIC_TEMPLATE.format(
        request=case["request"], answer=answer, rubric=case["answer_rubric"]
    )
    response = client.messages.create(
        model=model,
        max_tokens=200,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = "".join(getattr(block, "text", "") for block in response.content).strip()
    try:
        start, end = raw.index("{"), raw.rindex("}") + 1
        data = json.loads(raw[start:end])
    except (ValueError, json.JSONDecodeError):
        return False, f"unparseable judge reply: {raw[:120]}"
    return bool(data.get("pass")), str(data.get("reason", ""))[:200]
